"""OIDC discovery, authorization-code exchange and ID-token verification."""

import base64
import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import quote_plus, urlencode, urlsplit

import httpx
import jwt
from pydantic import BaseModel, ConfigDict, Field, SecretStr, TypeAdapter

from app.application.accounts import normalize_email
from app.application.sso import ExternalIdentity, SsoProviderError
from app.core.config import settings

logger = logging.getLogger(__name__)

ID_TOKEN_CLOCK_SKEW_SECONDS = 5


class OidcError(SsoProviderError):
    pass


class Provider(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,31}$")
    name: str = Field(min_length=1, max_length=80)
    issuer: str = Field(min_length=1, max_length=512)
    client_id: str = Field(min_length=1, max_length=512)
    client_secret: SecretStr
    token_auth_method: Literal["client_secret_basic", "client_secret_post"] = "client_secret_basic"
    pkce_s256_supported: bool = False
    trust_email_claim: bool = False


def _url(value: str, *, local: bool = False) -> str:
    parts = urlsplit(value)
    if (parts.scheme != "https" and not (
        local and parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1")
    )) or not parts.hostname or parts.username or parts.password or parts.fragment or parts.query:
        raise OidcError("Invalid OIDC URL")
    return value


def providers() -> dict[str, Provider]:
    try:
        values = TypeAdapter(list[Provider]).validate_json(settings.SSO_PROVIDERS_JSON.get_secret_value())
        result = {p.id: p for p in values}
        if len(result) != len(values) or len({p.issuer for p in values}) != len(values):
            raise ValueError("Duplicate provider id or issuer")
        for provider in values:
            _url(provider.issuer)
            if provider.issuer.endswith("/") or not provider.client_secret.get_secret_value():
                raise ValueError("Invalid provider configuration")
        if values:
            _url(settings.SSO_REDIRECT_URI, local=True)
        return result
    except (ValueError, TypeError) as exc:
        raise OidcError("Invalid SSO configuration") from exc


def _transaction_key() -> bytes:
    return hashlib.sha256(("oidc-transaction:" + settings.JWT_SECRET_KEY).encode()).digest()


def read_transaction(value: str) -> dict:
    try:
        return jwt.decode(value, _transaction_key(), algorithms=["HS256"], audience="oidc-transaction",
                          options={"require": ["aud", "exp", "iat", "state", "nonce", "verifier", "provider", "mode"]})
    except jwt.InvalidTokenError as exc:
        logger.warning("OIDC transaction rejected: %s", type(exc).__name__)
        raise OidcError("Invalid or expired SSO transaction") from exc


async def _discovery(client: httpx.AsyncClient, provider: Provider) -> dict:
    response = await client.get(provider.issuer + "/.well-known/openid-configuration")
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or data.get("issuer") != provider.issuer:
        raise OidcError("OIDC issuer mismatch")
    methods = data.get("code_challenge_methods_supported")
    if not ((isinstance(methods, list) and "S256" in methods) or (
        methods is None and provider.pkce_s256_supported
    )):
        raise OidcError("Provider does not advertise PKCE S256")
    auth_methods = data.get("token_endpoint_auth_methods_supported")
    if auth_methods is not None and (
        not isinstance(auth_methods, list) or provider.token_auth_method not in auth_methods
    ):
        raise OidcError("Unsupported token endpoint authentication method")
    for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not isinstance(data.get(key), str):
            raise OidcError("Invalid discovery document")
        _url(data[key])
    return data


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=10, follow_redirects=False)


NATIVE_CODE_AUDIENCE = "sso-native-code"


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def issue_native_code(user_id: str, version: int, challenge: str, client: str = "native") -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({
        "aud": NATIVE_CODE_AUDIENCE, "iat": now, "exp": now + timedelta(seconds=60),
        "sub": user_id, "version": version, "challenge": challenge, "client": client,
    }, _transaction_key(), algorithm="HS256")


def read_native_code(value: str) -> dict:
    return jwt.decode(value, _transaction_key(), algorithms=["HS256"], audience=NATIVE_CODE_AUDIENCE,
                      options={"require": ["exp", "iat"]})


async def start(
    provider: Provider, mode: str, user_id: str | None, version: int | None, activation: str | None,
    native: tuple[str, str] | None = None, client: str = "native",
) -> tuple[str, str]:
    if mode not in ("login", "link", "activate") or (mode == "activate") != (activation is not None):
        raise OidcError("Invalid SSO operation")
    if native is not None and mode != "login":
        raise OidcError("Native SSO supports login only")
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    challenge = pkce_challenge(verifier)
    now = datetime.now(timezone.utc)
    transaction = jwt.encode({
        "aud": "oidc-transaction", "iat": now, "exp": now + timedelta(minutes=5),
        "provider": provider.id, "mode": mode, "state": state, "nonce": nonce,
        "verifier": verifier, "user_id": user_id, "version": version, "activation": activation,
        "native": None if native is None else {"challenge": native[0], "return_uri": native[1], "client": client},
    }, _transaction_key(), algorithm="HS256")
    async with _client() as client:
        metadata = await _discovery(client, provider)
    # Native clients have no web cookie, so the signed transaction travels as the provider state.
    query = urlencode({
        "response_type": "code", "client_id": provider.client_id, "redirect_uri": settings.SSO_REDIRECT_URI,
        "scope": "openid email", "state": transaction if native is not None else state, "nonce": nonce,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    return metadata["authorization_endpoint"] + "?" + query, transaction


async def exchange(provider: Provider, transaction: dict, state: str, code: str) -> ExternalIdentity:
    if not isinstance(transaction.get("state"), str) or not hmac.compare_digest(transaction["state"], state):
        raise OidcError("Invalid SSO state")
    if not code or len(code) > 4096 or not isinstance(transaction.get("verifier"), str):
        raise OidcError("Invalid authorization code")
    async with _client() as client:
        metadata = await _discovery(client, provider)
        data = {
            "grant_type": "authorization_code", "code": code, "redirect_uri": settings.SSO_REDIRECT_URI,
            "code_verifier": transaction["verifier"],
        }
        secret = provider.client_secret.get_secret_value()
        auth = None
        if provider.token_auth_method == "client_secret_post":
            data.update(client_id=provider.client_id, client_secret=secret)
        else:
            auth = httpx.BasicAuth(quote_plus(provider.client_id), quote_plus(secret))
        response = await client.post(metadata["token_endpoint"], data=data, auth=auth)
        if response.is_error:
            logger.warning("OIDC token endpoint rejected provider %s with HTTP %s", provider.id, response.status_code)
        response.raise_for_status()
        token_data = response.json()
        id_token = token_data.get("id_token") if isinstance(token_data, dict) else None
        if not isinstance(id_token, str) or len(id_token) > 16384:
            raise OidcError("Missing ID token")
        header = jwt.get_unverified_header(id_token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise OidcError("Unsupported ID token algorithm")
        jwks_response = await client.get(metadata["jwks_uri"])
        jwks_response.raise_for_status()
        jwks = jwks_response.json()
        keys = jwks.get("keys", []) if isinstance(jwks, dict) else []
        matching = [key for key in keys if isinstance(key, dict) and key.get("kid") == header["kid"]
                    and key.get("kty") == "RSA" and key.get("use", "sig") == "sig"
                    and key.get("alg", "RS256") == "RS256"]
        if len(matching) != 1:
            raise OidcError("Unable to select ID token key")
        claims = jwt.decode(id_token, jwt.PyJWK.from_dict(matching[0]).key, algorithms=["RS256"],
                            audience=provider.client_id, issuer=provider.issuer, leeway=ID_TOKEN_CLOCK_SKEW_SECONDS,
                            options={"require": ["iss", "sub", "aud", "exp", "iat", "nonce"]})
    if not isinstance(claims.get("nonce"), str) or not isinstance(transaction.get("nonce"), str) or not hmac.compare_digest(claims["nonce"], transaction["nonce"]):
        raise OidcError("Invalid ID token nonce")
    if (claims.get("azp") is not None and claims["azp"] != provider.client_id) or (
        isinstance(claims["aud"], list) and len(claims["aud"]) > 1 and claims.get("azp") != provider.client_id
    ):
        raise OidcError("Invalid authorized party")
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject or len(subject) > 255 or not subject.isascii() or not subject.isprintable():
        raise OidcError("Invalid subject")
    return ExternalIdentity(provider.issuer, subject, _verified_email(claims, provider))


def _verified_email(claims: dict, provider: Provider) -> str | None:
    email = claims.get("email")
    verified = claims.get("email_verified")
    if not isinstance(email, str) or not (verified is True or (verified is None and provider.trust_email_claim)):
        return None
    try:
        return normalize_email(email)
    except ValueError:
        return None


class OidcGateway:
    def providers(self) -> dict[str, Provider]:
        return providers()

    def read_transaction(self, value: str) -> dict:
        return read_transaction(value)

    async def start(
        self, provider: Provider, mode: str, user_id: str | None, version: int | None, activation: str | None,
        native: tuple[str, str] | None = None, client: str = "native",
    ):
        try:
            return await start(provider, mode, user_id, version, activation, native, client)
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise OidcError("OIDC discovery failed") from exc

    async def exchange(self, provider: Provider, transaction: dict, state: str, code: str) -> ExternalIdentity:
        try:
            return await exchange(provider, transaction, state, code)
        except OidcError as exc:
            logger.warning("OIDC verification rejected provider %s: %s", provider.id, exc)
            raise
        except (httpx.HTTPError, jwt.PyJWTError, ValueError, TypeError) as exc:
            logger.warning("OIDC verification failed for provider %s: %s", provider.id, type(exc).__name__)
            raise OidcError("OIDC verification failed") from exc
