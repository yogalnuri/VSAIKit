import asyncio
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_password_hash, verify_password
from app.domain.authorization import UserRole
from app.domain.password_policy import password_expired, validate_password
from app.identity.models import Activation, IdentityUser

ACTIVATION_LIFETIME = timedelta(hours=24)
PASSWORD_MAX_AGE_DAYS = 90
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_DURATION = timedelta(minutes=15)
_DUMMY_HASH = "$2b$12$ASHk1ya3q1jRcbmqjPo0Ge2GN16Oz2KhEFPn5/lrFHUZ7fmAmyvm2"


class AccountError(Exception):
    pass


class PasswordExpired(AccountError):
    pass


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def normalize_email(email: str) -> str:
    value = email.strip().lower()
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("Invalid email") from exc
    if (
        len(value) > 255 or value.count("@") != 1
        or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ValueError("Invalid email")
    local, domain = value.split("@")
    if not local or not domain:
        raise ValueError("Invalid email")
    return value


async def create_account(
    session: AsyncSession, email: str, full_name: str | None, role: UserRole
) -> tuple[IdentityUser, str]:
    user = IdentityUser(email=normalize_email(email), full_name=full_name, role=role.value)
    session.add(user)
    await session.flush()
    return user, await issue_activation(session, user)


async def issue_activation(session: AsyncSession, user: IdentityUser) -> str:
    user = await session.scalar(
        select(IdentityUser).where(IdentityUser.id == user.id).with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None:
        raise AccountError("Account cannot be activated")
    if not user.is_active or user.password_hash is not None:
        raise AccountError("Account cannot be activated")
    await session.execute(delete(Activation).where(Activation.user_id == user.id))
    token = secrets.token_urlsafe(32)
    session.add(Activation(
        token_hash=_token_digest(token), user_id=user.id,
        expires_at=datetime.now(timezone.utc) + ACTIVATION_LIFETIME,
    ))
    await session.flush()
    return token


async def activate(
    session: AsyncSession, token: str, password: str, expected_email: str | None = None
) -> IdentityUser:
    validate_password(password)
    try:
        digest = _token_digest(token)
    except UnicodeEncodeError as exc:
        raise AccountError("Invalid or expired activation") from exc
    user_id = await session.scalar(
        select(Activation.user_id).where(Activation.token_hash == digest)
    )
    if user_id is None:
        raise AccountError("Invalid or expired activation")
    user = await session.scalar(
        select(IdentityUser).where(IdentityUser.id == user_id).with_for_update()
    )
    invitation = await session.scalar(
        select(Activation).where(Activation.token_hash == digest).with_for_update()
    )
    now = datetime.now(timezone.utc)
    if invitation is None or invitation.used_at is not None or invitation.expires_at <= now:
        raise AccountError("Invalid or expired activation")
    if (
        user is None or not user.is_active or user.password_hash is not None
        or (expected_email is not None and user.email != normalize_email(expected_email))
    ):
        raise AccountError("Invalid or expired activation")
    user.password_hash = await asyncio.to_thread(get_password_hash, password)
    user.password_changed_at = now
    user.token_version += 1
    invitation.used_at = now
    await session.flush()
    return user


async def _check_password(user: IdentityUser | None, password: str) -> None:
    hashed = user.password_hash if user is not None and user.password_hash else _DUMMY_HASH
    try:
        password.encode("utf-8")
    except UnicodeEncodeError:
        await asyncio.to_thread(verify_password, "invalid-encoded-password", hashed)
        valid = False
    else:
        valid = await asyncio.to_thread(verify_password, password, hashed)
    now = datetime.now(timezone.utc)
    if user is None or not user.is_active or user.password_hash is None:
        raise AccountError("Invalid credentials")
    if user.locked_until is not None and user.locked_until > now:
        raise AccountError("Invalid credentials")
    if not valid:
        user.failed_attempts += 1
        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.failed_attempts = 0
            user.locked_until = now + LOCKOUT_DURATION
        raise AccountError("Invalid credentials")
    user.failed_attempts = 0
    user.locked_until = None


async def verify_credentials(session: AsyncSession, email: str, password: str) -> IdentityUser:
    try:
        normalized = normalize_email(email)
    except ValueError:
        normalized = ""
    user = await session.scalar(
        select(IdentityUser).where(IdentityUser.email == normalized).with_for_update()
    )
    await _check_password(user, password)
    if user is None:
        raise AccountError("Invalid credentials")
    return user


async def authenticate(session: AsyncSession, email: str, password: str) -> IdentityUser:
    user = await verify_credentials(session, email, password)
    if user.password_changed_at is None or password_expired(
        user.password_changed_at, datetime.now(timezone.utc), PASSWORD_MAX_AGE_DAYS
    ):
        raise PasswordExpired("Password change required")
    return user


async def change_password(
    session: AsyncSession, user_id: UUID, current_password: str, new_password: str
) -> None:
    validate_password(new_password)
    user = await session.scalar(
        select(IdentityUser).where(IdentityUser.id == user_id).with_for_update()
    )
    await _check_password(user, current_password)
    if user is None or user.password_hash is None:
        raise AccountError("Invalid credentials")
    if await asyncio.to_thread(verify_password, new_password, user.password_hash):
        raise ValueError("New password must differ from current password")
    user.password_hash = await asyncio.to_thread(get_password_hash, new_password)
    user.password_changed_at = datetime.now(timezone.utc)
    user.token_version += 1
    await session.flush()
