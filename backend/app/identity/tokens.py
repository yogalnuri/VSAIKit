from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

import jwt

from app.core.config import settings
from app.domain.identity_token import permits_execution, token_lifetime, token_scope
from app.identity.models import IdentityUser

ISSUER = "ai-delivery-identity"
AUDIENCE = "ai-delivery-api"


def create_token(
    user: IdentityUser, purpose: str, scope: Literal["configuration", "execution"] = "execution",
    auth_method: Literal["password", "sso"] = "password",
) -> str:
    now = datetime.now(timezone.utc)
    lifetime = token_lifetime(purpose, user.session_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode({
        "iss": ISSUER, "aud": AUDIENCE, "sub": str(user.id),
        "iat": now, "exp": now + lifetime, "purpose": purpose, "version": user.token_version,
        "scope": scope, "auth_method": auth_method,
    }, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str, purpose: str) -> tuple[UUID, int]:
    payload = jwt.decode(
        token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM],
        issuer=ISSUER, audience=AUDIENCE,
        options={"require": ["iss", "aud", "sub", "iat", "exp", "purpose", "version"]},
    )
    if payload["purpose"] != purpose or type(payload["version"]) is not int:
        raise jwt.InvalidTokenError("Invalid identity token")
    if payload.get("auth_method", "password") not in ("password", "sso"):
        raise jwt.InvalidTokenError("Invalid authentication method")
    try:
        token_scope(payload.get("scope", "execution"))
    except ValueError as exc:
        raise jwt.InvalidTokenError("Invalid identity token scope") from exc
    try:
        return UUID(payload["sub"]), payload["version"]
    except (ValueError, TypeError) as exc:
        raise jwt.InvalidTokenError("Invalid identity token subject") from exc


def execution_allowed(token: str) -> bool:
    decode_token(token, "access")
    payload = jwt.decode(
        token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM],
        issuer=ISSUER, audience=AUDIENCE,
    )
    return permits_execution(token_scope(payload.get("scope", "execution")))


def password_authentication(token: str) -> bool:
    decode_token(token, "access")
    payload = jwt.decode(
        token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM],
        issuer=ISSUER, audience=AUDIENCE,
    )
    return payload.get("auth_method", "password") == "password"
