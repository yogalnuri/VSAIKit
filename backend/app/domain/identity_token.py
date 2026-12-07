"""Identity token purpose, scope and lifetime rules."""

from datetime import timedelta
from typing import Any, Literal

TokenScope = Literal["configuration", "execution"]
SESSION_MINUTES_MIN = 5
SESSION_MINUTES_MAX = 43200


def token_lifetime(purpose: str, access_minutes: int) -> timedelta:
    if purpose == "access":
        return timedelta(minutes=access_minutes)
    if purpose == "password_change":
        return timedelta(minutes=10)
    raise ValueError("Invalid token purpose")


def token_scope(value: Any) -> TokenScope:
    if value not in ("configuration", "execution"):
        raise ValueError("Invalid identity token scope")
    return value


def permits_execution(scope: TokenScope) -> bool:
    return scope == "execution"
