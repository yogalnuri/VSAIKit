from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

import jwt

from app.core.config import settings
from app.identity.models import IdentityUser

ISSUER = "ai-delivery-identity"
AUDIENCE = "ai-delivery-api"


def create_token(
    user: IdentityUser, purpose: str, scope: Literal["configuration", "execution"] = "execution"
) -> str:
    if purpose not in ("access", "password_change"):
        raise ValueError("Invalid token purpose")
    now = datetime.now(timezone.utc)
    lifetime = (
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        if purpose == "access" else timedelta(minutes=10)
    )
    return jwt.encode({
        "iss": ISSUER, "aud": AUDIENCE, "sub": str(user.id),
        "iat": now, "exp": now + lifetime, "purpose": purpose, "version": user.token_version,
        "scope": scope,
    }, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str, purpose: str) -> tuple[UUID, int]:
    payload = jwt.decode(
        token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM],
        issuer=ISSUER, audience=AUDIENCE,
        options={"require": ["iss", "aud", "sub", "iat", "exp", "purpose", "version"]},
    )
    if payload["purpose"] != purpose or type(payload["version"]) is not int:
        raise jwt.InvalidTokenError("Invalid identity token")
    if payload.get("scope", "execution") not in ("configuration", "execution"):
        raise jwt.InvalidTokenError("Invalid identity token scope")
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
    return payload.get("scope", "execution") == "execution"
