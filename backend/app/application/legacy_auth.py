"""Legacy single-database login use cases."""

from dataclasses import dataclass, field
from typing import Literal, Protocol
from uuid import UUID

Scope = Literal["configuration", "execution"]
_DUMMY_HASH = "$2b$12$ASHk1ya3q1jRcbmqjPo0Ge2GN16Oz2KhEFPn5/lrFHUZ7fmAmyvm2"


@dataclass(frozen=True)
class LegacyUser:
    id: UUID
    active: bool
    password_hash: str | None = field(repr=False)


class LegacyAuthRepository(Protocol):
    async def identify(self, email: str) -> None: ...
    async def find_by_email(self, email: str) -> LegacyUser | None: ...


class LegacyPasswordVerifier(Protocol):
    async def verify(self, password: str, hashed: str) -> bool: ...


class LegacyTokenIssuer(Protocol):
    def issue(self, user_id: UUID, scope: Scope) -> str: ...


class InvalidCredentials(Exception):
    pass


class LegacyAuthService:
    def __init__(self, repository: LegacyAuthRepository, hasher: LegacyPasswordVerifier, tokens: LegacyTokenIssuer):
        self._repository = repository
        self._hasher = hasher
        self._tokens = tokens

    async def identify(self, email: str) -> str:
        await self._repository.identify(email.strip())
        return "password"

    async def login(self, email: str, password: str, scope: Scope) -> str:
        user = await self._repository.find_by_email(email)
        password_valid = await self._hasher.verify(
            password, user.password_hash if user and user.password_hash else _DUMMY_HASH,
        )
        if user is None or not user.active or not password_valid:
            raise InvalidCredentials("Incorrect email or password")
        return self._tokens.issue(user.id, scope)
