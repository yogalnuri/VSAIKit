"""Console access use cases: Argos SSO in, a RAG-scoped token out."""

import base64
import hashlib
import secrets
from dataclasses import dataclass
from typing import Protocol

from app.application.ports import TokenVerifier
from app.domain.access import AccessLevel
from app.domain.errors import RagAuthError


class ConsoleAccessError(Exception):
    """Base error for console access failures; the message is safe to show to the user."""


class NoProjectAccess(ConsoleAccessError):
    pass


class SsoFailed(ConsoleAccessError):
    pass


class IdentityUnavailable(ConsoleAccessError):
    pass


class InvalidCredentials(ConsoleAccessError):
    pass


class PasswordChangeRequired(ConsoleAccessError):
    pass


@dataclass(frozen=True)
class SsoProvider:
    id: str
    name: str


@dataclass(frozen=True)
class SsoStart:
    authorization_url: str
    verifier: str


@dataclass(frozen=True)
class ConsoleSession:
    token: str
    access_level: AccessLevel


class IdentityGateway(Protocol):
    """Port to the Argos backend identity service."""

    def sso_providers(self) -> list[SsoProvider]: ...

    def sso_start(self, provider_id: str, code_challenge: str, return_uri: str) -> str: ...

    def sso_exchange(self, code: str, code_verifier: str) -> str: ...

    def password_login(self, email: str, password: str) -> str: ...

    def accessible_project_ids(self, session_token: str) -> list[str]: ...

    def rag_token(self, session_token: str, project_id: str) -> str | None: ...


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class ConsoleSsoLogin:
    def __init__(self, gateway: IdentityGateway, verifier: TokenVerifier, callback_uri: str):
        self._gateway = gateway
        self._verifier = verifier
        self._callback_uri = callback_uri

    def providers(self) -> list[SsoProvider]:
        return self._gateway.sso_providers()

    def start(self, provider_id: str) -> SsoStart:
        code_verifier, code_challenge = pkce_pair()
        url = self._gateway.sso_start(provider_id, code_challenge, self._callback_uri)
        return SsoStart(authorization_url=url, verifier=code_verifier)

    def complete(self, code: str, code_verifier: str) -> ConsoleSession:
        return _console_session(self._gateway, self._verifier, self._gateway.sso_exchange(code, code_verifier))


class ConsolePasswordLogin:
    """Same account as the backend: email and password checked by Argos."""

    def __init__(self, gateway: IdentityGateway, verifier: TokenVerifier):
        self._gateway = gateway
        self._verifier = verifier

    def login(self, email: str, password: str) -> ConsoleSession:
        return _console_session(self._gateway, self._verifier, self._gateway.password_login(email, password))


def _console_session(gateway: IdentityGateway, verifier: TokenVerifier, session_token: str) -> ConsoleSession:
    for project_id in gateway.accessible_project_ids(session_token):
        token = gateway.rag_token(session_token, project_id)
        if token is None:
            continue
        try:
            principal = verifier.verify(token)
        except RagAuthError:
            # The backend issues tokens for every RAG; only this RAG's project is accepted.
            continue
        return ConsoleSession(token=token, access_level=principal.access_level)
    raise NoProjectAccess("No tienes acceso al proyecto de este RAG.")
