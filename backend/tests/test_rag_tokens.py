from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import SecretStr

from app.core.config import settings
from app.identity import rag_tokens


@pytest.fixture
def signing_key(monkeypatch):
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    monkeypatch.setattr(settings, "RAG_TOKEN_PRIVATE_KEY", SecretStr(pem))
    return key.public_key()


def test_rag_token_is_ed25519_scoped_to_one_rag_and_project(signing_key) -> None:
    user_id, project_id, rag_id = uuid4(), uuid4(), uuid4()
    token = rag_tokens.issue_rag_token(user_id=user_id, project_id=project_id, rag_id=rag_id, access_level="read")
    header = jwt.get_unverified_header(token)
    claims = jwt.decode(token, signing_key, algorithms=["EdDSA"], audience=str(rag_id), issuer="argos-backend")
    assert header["alg"] == "EdDSA" and header["kid"] == settings.RAG_TOKEN_KEY_ID
    assert claims["sub"] == str(user_id)
    assert claims["project_id"] == str(project_id)
    assert claims["scope"] == "read"
    assert claims["exp"] - claims["iat"] == settings.RAG_TOKEN_TTL_MINUTES * 60


def test_rag_token_requires_configured_signing_key(monkeypatch) -> None:
    monkeypatch.setattr(settings, "RAG_TOKEN_PRIVATE_KEY", SecretStr(""))
    with pytest.raises(rag_tokens.RagTokenUnavailable):
        rag_tokens.issue_rag_token(user_id=uuid4(), project_id=uuid4(), rag_id=uuid4(), access_level="write")
