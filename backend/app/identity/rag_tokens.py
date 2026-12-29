"""Short-lived Ed25519 tokens that let the extension call one project's RAG service."""

from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID, uuid4

import jwt

from app.core.config import settings

RAG_TOKEN_ISSUER = "argos-backend"
RAG_TOKEN_ALGORITHM = "EdDSA"


class RagTokenUnavailable(RuntimeError):
    pass


def issue_rag_token(
    *, user_id: UUID, project_id: UUID, rag_id: UUID, access_level: Literal["read", "write"]
) -> str:
    private_key = settings.RAG_TOKEN_PRIVATE_KEY.get_secret_value()
    if not private_key:
        raise RagTokenUnavailable("La firma de tokens RAG no está configurada.")
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "iss": RAG_TOKEN_ISSUER,
            "aud": str(rag_id),
            "sub": str(user_id),
            "project_id": str(project_id),
            "scope": access_level,
            "iat": now,
            "exp": now + timedelta(minutes=settings.RAG_TOKEN_TTL_MINUTES),
            "jti": str(uuid4()),
        },
        private_key,
        algorithm=RAG_TOKEN_ALGORITHM,
        headers={"kid": settings.RAG_TOKEN_KEY_ID},
    )
