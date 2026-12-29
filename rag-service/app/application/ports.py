from typing import Protocol

from app.domain.access import RagPrincipal


class TokenVerifier(Protocol):
    """Turns a bearer token into a principal scoped to this RAG and project."""

    def verify(self, token: str) -> RagPrincipal: ...
