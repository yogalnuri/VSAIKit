"""Validate Argos-issued RAG tokens with the backend's public Ed25519 key."""

from typing import Any

import jwt

from app.domain.access import ACCESS_LEVELS, RagPrincipal
from app.domain.errors import RagAuthError

RAG_TOKEN_ISSUER = "argos-backend"
RAG_TOKEN_ALGORITHM = "EdDSA"
REQUIRED_CLAIMS = ["iss", "aud", "sub", "project_id", "scope", "iat", "exp", "jti"]


class JwtTokenVerifier:
    def __init__(self, *, public_key: str, rag_id: str, project_id: str):
        self._public_key = public_key
        self._rag_id = rag_id
        self._project_id = project_id

    def verify(self, token: str) -> RagPrincipal:
        payload = self._decode(token)
        if payload["project_id"] != self._project_id:
            raise RagAuthError("El token no pertenece a este proyecto.")
        level = payload["scope"]
        if level not in ACCESS_LEVELS:
            raise RagAuthError("Ámbito de token no válido.")
        return RagPrincipal(payload["sub"], payload["project_id"], level)

    def _decode(self, token: str) -> dict[str, Any]:
        try:
            return jwt.decode(
                token, self._public_key, algorithms=[RAG_TOKEN_ALGORITHM], audience=self._rag_id,
                issuer=RAG_TOKEN_ISSUER, options={"require": REQUIRED_CLAIMS},
            )
        except jwt.PyJWTError as exc:
            raise RagAuthError("Token RAG no válido o caducado.") from exc
