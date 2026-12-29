from app.application.ports import TokenVerifier
from app.domain.access import AccessLevel, RagPrincipal
from app.domain.errors import RagAuthError


def authorize(verifier: TokenVerifier, token: str | None, required: AccessLevel) -> RagPrincipal:
    if not token:
        raise RagAuthError("Falta el token RAG.")
    principal = verifier.verify(token)
    if not principal.allows(required):
        raise RagAuthError("El token no permite modificar el RAG.")
    return principal
