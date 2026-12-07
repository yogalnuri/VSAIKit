"""Identity account lifecycle and authentication use cases."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.domain.authorization import UserRole
from app.domain.password_policy import password_expired, validate_password

ACTIVATION_LIFETIME = timedelta(minutes=30)
PASSWORD_MAX_AGE_DAYS = 90
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_DURATION = timedelta(minutes=15)
_DUMMY_HASH = "$2b$12$ASHk1ya3q1jRcbmqjPo0Ge2GN16Oz2KhEFPn5/lrFHUZ7fmAmyvm2"


class AccountError(Exception):
    pass


class PasswordExpired(AccountError):
    pass


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _digest(token: str) -> str:
    try:
        return token_digest(token)
    except UnicodeEncodeError as exc:
        raise AccountError("Invalid or expired activation") from exc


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


@dataclass
class Account:
    id: UUID
    email: str
    is_active: bool
    password_hash: str | None = field(repr=False)
    password_changed_at: datetime | None
    token_version: int
    failed_attempts: int
    locked_until: datetime | None


@dataclass(frozen=True)
class Activation:
    user_id: UUID
    expires_at: datetime
    used_at: datetime | None


class AccountRepository(Protocol):
    async def create(self, email: str, full_name: str | None, role: UserRole) -> Account: ...
    async def user_by_id(self, user_id: UUID) -> Account | None: ...
    async def user_by_email(self, email: str) -> Account | None: ...
    async def activation_user_id(self, digest: str) -> UUID | None: ...
    async def activation(self, digest: str) -> Activation | None: ...
    async def replace_activation(self, user_id: UUID, digest: str, expires_at: datetime) -> None: ...
    async def use_activation(self, digest: str, used_at: datetime) -> None: ...
    def save_user(self, user: Account) -> None: ...
    async def flush(self) -> None: ...


class PasswordHasher(Protocol):
    async def hash(self, password: str) -> str: ...
    async def verify(self, password: str, hashed: str) -> bool: ...


class AccountService:
    def __init__(
        self, repository: AccountRepository, hasher: PasswordHasher,
        now: Callable[[], datetime], new_token: Callable[[], str],
    ):
        self._repository = repository
        self._hasher = hasher
        self._now = now
        self._new_token = new_token

    async def create(self, email: str, full_name: str | None, role: UserRole) -> tuple[Account, str]:
        user = await self._repository.create(normalize_email(email), full_name, role)
        return user, await self.issue_activation(user.id)

    async def issue_activation(self, user_id: UUID) -> str:
        user = await self._repository.user_by_id(user_id)
        if user is None or not user.is_active or user.password_hash is not None:
            raise AccountError("Account cannot be activated")
        token = self._new_token()
        await self._repository.replace_activation(user.id, token_digest(token), self._now() + ACTIVATION_LIFETIME)
        await self._repository.flush()
        return token

    async def _pending_activation(self, digest: str, expected_email: str | None) -> Account:
        user_id = await self._repository.activation_user_id(digest)
        if user_id is None:
            raise AccountError("Invalid or expired activation")
        user = await self._repository.user_by_id(user_id)
        invitation = await self._repository.activation(digest)
        if invitation is None or invitation.used_at is not None or invitation.expires_at <= self._now():
            raise AccountError("Invalid or expired activation")
        if (
            user is None or not user.is_active or user.password_hash is not None
            or (expected_email is not None and user.email != normalize_email(expected_email))
        ):
            raise AccountError("Invalid or expired activation")
        return user

    async def activate(self, token: str, password: str, expected_email: str | None = None) -> Account:
        validate_password(password)
        digest = _digest(token)
        user = await self._pending_activation(digest, expected_email)
        now = self._now()
        user.password_hash = await self._hasher.hash(password)
        user.password_changed_at = now
        user.token_version += 1
        self._repository.save_user(user)
        await self._repository.use_activation(digest, now)
        await self._repository.flush()
        return user

    async def activate_verified_identity(self, digest: str, verified_email: str) -> Account:
        user = await self._pending_activation(digest, verified_email)
        user.token_version += 1
        self._repository.save_user(user)
        await self._repository.use_activation(digest, self._now())
        await self._repository.flush()
        return user

    async def active_user_id_for_email(self, email: str) -> UUID | None:
        user = await self._repository.user_by_email(normalize_email(email))
        return user.id if user is not None and user.is_active else None

    async def _check_password(self, user: Account | None, password: str) -> None:
        hashed = user.password_hash if user is not None and user.password_hash else _DUMMY_HASH
        try:
            password.encode("utf-8")
        except UnicodeEncodeError:
            await self._hasher.verify("invalid-encoded-password", hashed)
            valid = False
        else:
            valid = await self._hasher.verify(password, hashed)
        now = self._now()
        if user is None or not user.is_active or user.password_hash is None:
            raise AccountError("Invalid credentials")
        if user.locked_until is not None and user.locked_until > now:
            raise AccountError("Invalid credentials")
        if not valid:
            user.failed_attempts += 1
            if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
                user.failed_attempts = 0
                user.locked_until = now + LOCKOUT_DURATION
            self._repository.save_user(user)
            raise AccountError("Invalid credentials")
        user.failed_attempts = 0
        user.locked_until = None
        self._repository.save_user(user)

    async def verify_credentials(self, email: str, password: str) -> Account:
        try:
            normalized = normalize_email(email)
        except ValueError:
            normalized = ""
        user = await self._repository.user_by_email(normalized)
        await self._check_password(user, password)
        if user is None:
            raise AccountError("Invalid credentials")
        return user

    async def authenticate(self, email: str, password: str) -> Account:
        user = await self.verify_credentials(email, password)
        if user.password_changed_at is None or password_expired(
            user.password_changed_at, self._now(), PASSWORD_MAX_AGE_DAYS
        ):
            raise PasswordExpired("Password change required")
        return user

    async def change_password(self, user_id: UUID, current_password: str, new_password: str) -> None:
        validate_password(new_password)
        user = await self._repository.user_by_id(user_id)
        await self._check_password(user, current_password)
        if user is None or user.password_hash is None:
            raise AccountError("Invalid credentials")
        if await self._hasher.verify(new_password, user.password_hash):
            raise ValueError("New password must differ from current password")
        user.password_hash = await self._hasher.hash(new_password)
        user.password_changed_at = self._now()
        user.token_version += 1
        self._repository.save_user(user)
        await self._repository.flush()
