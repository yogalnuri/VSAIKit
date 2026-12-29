from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.domain.errors import RagAuthError
from app.infrastructure.jwt_token_verifier import JwtTokenVerifier
from app.infrastructure.settings import Settings
from app.main import create_app

RAG_ID = str(uuid4())
PROJECT_ID = str(uuid4())
PRIVATE_KEY = Ed25519PrivateKey.generate()
PUBLIC_PEM = PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
).decode()


def make_token(**overrides) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "iss": "argos-backend", "aud": RAG_ID, "sub": str(uuid4()), "project_id": PROJECT_ID,
        "scope": "read", "iat": now, "exp": now + timedelta(minutes=15), "jti": str(uuid4()),
    }
    claims.update(overrides)
    return jwt.encode(claims, PRIVATE_KEY, algorithm="EdDSA", headers={"kid": "argos-rag-1"})


def check(token: str, required: str = "read"):
    verifier = JwtTokenVerifier(public_key=PUBLIC_PEM, rag_id=RAG_ID, project_id=PROJECT_ID)
    principal = verifier.verify(token)
    if not principal.allows(required):
        raise RagAuthError("El token no permite modificar el RAG.")
    return principal


def make_client() -> TestClient:
    settings = Settings(ID=RAG_ID, PROJECT_ID=PROJECT_ID, TOKEN_PUBLIC_KEY=PUBLIC_PEM)
    return TestClient(create_app(settings))


def test_valid_write_token_satisfies_write_requirement() -> None:
    principal = check(make_token(scope="write"), required="write")
    assert principal.access_level == "write"


def test_read_token_cannot_write() -> None:
    with pytest.raises(RagAuthError):
        check(make_token(scope="read"), required="write")


@pytest.mark.parametrize("overrides", [
    {"aud": str(uuid4())},
    {"project_id": str(uuid4())},
    {"exp": datetime.now(timezone.utc) - timedelta(seconds=1)},
])
def test_wrong_audience_project_or_expired_token_is_rejected(overrides: dict) -> None:
    with pytest.raises(RagAuthError):
        check(make_token(**overrides))


def test_status_endpoint_requires_bearer_token() -> None:
    client = make_client()
    assert client.get("/v1/status").status_code == 401
    response = client.get("/v1/status", headers={"Authorization": f"Bearer {make_token()}"})
    assert response.status_code == 200
    assert response.json()["access_level"] == "read"


def test_readyz_reports_unready_until_model_loaded() -> None:
    client = make_client()
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 503
