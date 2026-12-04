from datetime import datetime, timedelta, timezone

MIN_PASSWORD_LENGTH = 6
MAX_PASSWORD_BYTES = 72


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must contain at least {MIN_PASSWORD_LENGTH} characters")
    try:
        byte_length = len(password.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise ValueError("Password must contain valid UTF-8 characters") from exc
    if byte_length > MAX_PASSWORD_BYTES:
        raise ValueError(f"Password must not exceed {MAX_PASSWORD_BYTES} UTF-8 bytes")
    if not (
        any(char.isupper() for char in password)
        and any(char.islower() for char in password)
        and any(char.isdecimal() for char in password)
        and any(not char.isalnum() and not char.isspace() for char in password)
    ):
        raise ValueError("Password must include uppercase, lowercase, a number and a special character")


def password_expired(changed_at: datetime, now: datetime, max_age_days: int) -> bool:
    if changed_at.utcoffset() is None or now.utcoffset() is None:
        raise ValueError("Password timestamps must include a timezone")
    if max_age_days <= 0:
        raise ValueError("Password maximum age must be positive")
    return now.astimezone(timezone.utc) >= changed_at.astimezone(timezone.utc) + timedelta(days=max_age_days)
