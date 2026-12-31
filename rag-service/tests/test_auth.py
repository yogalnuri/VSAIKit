from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.application.console_access import (
    ConsolePasswordLogin, ConsoleSsoLogin, InvalidCredentials, NoProjectAccess,
)
from app.domain.errors import RagAuthError
from app.infrastructure.jwt_token_verifier import JwtTokenVerifier
from app.infrastructure.settings import Settings
from app.main import create_app
from app.presentation.api import CONSOLE_COOKIE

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


class FakeGateway:
    def __init__(self, tokens_by_project: dict[str, str | None]):
        self.tokens_by_project = tokens_by_project
        self.exchanged: tuple[str, str] | None = None

    def sso_providers(self):
        return []

    def sso_start(self, provider_id: str, code_challenge: str, return_uri: str) -> str:
        return "https://login.example.com/authorize"

    def sso_exchange(self, code: str, code_verifier: str) -> str:
        self.exchanged = (code, code_verifier)
        return "backend-session"

    def accessible_project_ids(self, session_token: str) -> list[str]:
        return list(self.tokens_by_project)

    def rag_token(self, session_token: str, project_id: str) -> str | None:
        return self.tokens_by_project[project_id]


def test_console_sso_picks_only_the_token_for_this_rag() -> None:
    other_rag_token = make_token(aud=str(uuid4()), project_id=str(uuid4()))
    own_token = make_token(scope="write")
    verifier = JwtTokenVerifier(public_key=PUBLIC_PEM, rag_id=RAG_ID, project_id=PROJECT_ID)
    gateway = FakeGateway({"other": other_rag_token, "own": own_token, "none": None})
    session = ConsoleSsoLogin(gateway, verifier, "http://localhost:8100/v1/console/sso/callback").complete("code", "verifier")
    assert session.token == own_token
    assert session.access_level == "write"
    assert gateway.exchanged == ("code", "verifier")


def test_console_sso_without_project_for_this_rag_is_denied() -> None:
    verifier = JwtTokenVerifier(public_key=PUBLIC_PEM, rag_id=RAG_ID, project_id=PROJECT_ID)
    login = ConsoleSsoLogin(FakeGateway({"other": make_token(aud=str(uuid4()))}), verifier, "http://x/cb")
    with pytest.raises(NoProjectAccess):
        login.complete("code", "verifier")


class FakePasswordGateway(FakeGateway):
    def __init__(self, tokens_by_project, password_error=None):
        super().__init__(tokens_by_project)
        self.password_error = password_error

    def password_login(self, email: str, password: str) -> str:
        if self.password_error:
            raise self.password_error
        return "backend-session"


def test_console_password_login_picks_token_for_this_rag() -> None:
    own_token = make_token(scope="read")
    verifier = JwtTokenVerifier(public_key=PUBLIC_PEM, rag_id=RAG_ID, project_id=PROJECT_ID)
    session = ConsolePasswordLogin(FakePasswordGateway({"own": own_token}), verifier).login("a@b.com", "secret")
    assert session.token == own_token


def test_console_password_login_with_wrong_password_is_rejected() -> None:
    verifier = JwtTokenVerifier(public_key=PUBLIC_PEM, rag_id=RAG_ID, project_id=PROJECT_ID)
    login = ConsolePasswordLogin(FakePasswordGateway({}, InvalidCredentials("no")), verifier)
    with pytest.raises(InvalidCredentials):
        login.login("a@b.com", "bad")


def test_console_password_login_without_project_for_this_rag_is_denied() -> None:
    verifier = JwtTokenVerifier(public_key=PUBLIC_PEM, rag_id=RAG_ID, project_id=PROJECT_ID)
    login = ConsolePasswordLogin(FakePasswordGateway({"other": make_token(aud=str(uuid4()))}), verifier)
    with pytest.raises(NoProjectAccess):
        login.login("a@b.com", "secret")


def test_sso_callback_without_verifier_cookie_is_rejected() -> None:
    client = make_client()
    response = client.get("/v1/console/sso/callback", params={"code": "abc"}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/?sso=expired"
    assert CONSOLE_COOKIE not in response.cookies


def test_console_cookie_reads_but_never_writes() -> None:
    client = make_client()
    client.cookies.set(CONSOLE_COOKIE, make_token())
    assert client.get("/v1/status").status_code == 200
    assert client.post("/v1/reindex").status_code == 401
