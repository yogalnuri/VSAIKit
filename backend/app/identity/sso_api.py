"""HTTP adapter for OIDC login and authenticated account linking."""

import hmac
import logging
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID

import jwt
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy.exc import IntegrityError

from app.application.accounts import AccountError, token_digest
from app.application.identity_management import IdentityError
from app.application.sso import SsoIdentityConflict, SsoProviderError, link_identity, sso_login_user
from app.core.config import settings
from app.composition import account_service, identity_management, sso_gateway, sso_repository
from app.identity.api import CurrentUser, IdentityRoute, Session, current_user, require_admin
from app.identity.models import IdentityProvider
from app.infrastructure.identity_providers import (
    configured_providers, encrypt_secret, locked_provider_row, provider_rows, stored_provider, validate_provider,
)
from app.infrastructure.oidc import Provider
from app.identity.tokens import create_token
from app.infrastructure.oidc import issue_native_code, pkce_challenge, read_native_code

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth/sso", route_class=IdentityRoute)
PKCE_PATTERN = r"^[A-Za-z0-9_-]+$"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost"}


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(max_length=32)
    mode: Literal["login", "link", "activate"]
    token: str | None = Field(default=None, min_length=1, max_length=256)
    client: Literal["web", "native", "rag"] = "web"
    code_challenge: str | None = Field(default=None, min_length=43, max_length=128, pattern=PKCE_PATTERN)
    return_uri: str | None = Field(default=None, max_length=512)


class CallbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transaction: str = Field(min_length=1, max_length=8192)
    state: str = Field(min_length=1, max_length=8192)
    code: str = Field(min_length=1, max_length=4096)


class ExchangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=4096)
    code_verifier: str = Field(min_length=43, max_length=128, pattern=PKCE_PATTERN)


async def _providers(session: Session):
    try:
        return await configured_providers(session, sso_gateway().providers())
    except SsoProviderError as exc:
        logger.error("SSO provider configuration is invalid")
        raise HTTPException(status_code=503, detail="SSO configuration unavailable") from exc


async def _actor(request: Request, session: Session):
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer ") or not header[7:]:
        raise HTTPException(status_code=401, detail="Authentication required")
    return await current_user(session, header[7:])


@router.get("/providers")
async def available(response: Response, session: Session):
    response.headers["Cache-Control"] = "no-store"
    return [{"id": provider.id, "name": provider.name} for provider in (await _providers(session)).values()]


def _loopback_uri(value: str) -> bool:
    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError:
        return False
    return (parsed.scheme == "http" and parsed.hostname in LOOPBACK_HOSTS and port is not None
            and not parsed.username and not parsed.password and not parsed.fragment)


def _rag_return_uris() -> set[str]:
    return {uri.strip() for uri in settings.SSO_RAG_RETURN_URIS.split(",") if uri.strip()}


@router.post("/start")
async def start(payload: StartRequest, request: Request, response: Response, session: Session):
    response.headers["Cache-Control"] = "no-store"
    provider = (await _providers(session)).get(payload.provider)
    if provider is None:
        raise HTTPException(status_code=404, detail="SSO provider unavailable")
    native = None
    if payload.client in ("native", "rag"):
        if payload.mode != "login" or payload.code_challenge is None or payload.return_uri is None:
            raise HTTPException(status_code=400, detail="Invalid native SSO request")
        if payload.client == "native" and not _loopback_uri(payload.return_uri):
            raise HTTPException(status_code=400, detail="Invalid native SSO request")
        if payload.client == "rag" and payload.return_uri not in _rag_return_uris():
            raise HTTPException(status_code=400, detail="RAG return URI not allowed")
        native = (payload.code_challenge, payload.return_uri)
    elif payload.code_challenge is not None or payload.return_uri is not None:
        raise HTTPException(status_code=400, detail="Native fields not allowed for web clients")
    user = await _actor(request, session) if payload.mode == "link" else None
    activation = None
    if payload.mode == "activate":
        if payload.token is None:
            raise HTTPException(status_code=400, detail="Activation token required")
        try:
            activation = token_digest(payload.token)
        except UnicodeEncodeError as exc:
            raise HTTPException(status_code=400, detail="Invalid activation token") from exc
    elif payload.token is not None:
        raise HTTPException(status_code=400, detail="Activation token not allowed for this mode")
    try:
        url, transaction = await sso_gateway().start(
            provider, payload.mode, str(user.id) if user else None,
            user.token_version if user else None, activation, native, payload.client,
        )
    except SsoProviderError as exc:
        logger.warning("SSO discovery failed for provider %s", provider.id)
        raise HTTPException(status_code=503, detail="SSO provider unavailable") from exc
    return {"authorization_url": url, "transaction": transaction}


@router.post("/callback")
async def callback(payload: CallbackRequest, response: Response, session: Session):
    response.headers["Cache-Control"] = "no-store"
    try:
        gateway = sso_gateway()
        transaction = gateway.read_transaction(payload.transaction)
        provider = (await _providers(session)).get(transaction.get("provider"))
        if provider is None or transaction.get("mode") not in ("login", "link", "activate"):
            raise SsoProviderError("Invalid SSO transaction")
        native = transaction.get("native")
        if native is not None and payload.state != payload.transaction:
            raise SsoProviderError("Invalid native SSO state")
        state = transaction["state"] if native is not None else payload.state
        identity = await gateway.exchange(provider, transaction, state, payload.code)
    except (SsoProviderError, TypeError) as exc:
        logger.warning("SSO callback rejected: %s", type(exc).__name__)
        raise HTTPException(status_code=401, detail="SSO authentication failed") from exc
    repository = sso_repository(session)
    service, users = identity_management(session)
    if transaction["mode"] == "link":
        try:
            user_id = UUID(transaction["user_id"])
            version = transaction["version"]
            if type(version) is not int:
                raise ValueError("Invalid version")
            await service.token_user(user_id, version)
            await link_identity(repository, user_id, identity)
            await session.commit()
        except (ValueError, TypeError, KeyError, IdentityError, SsoIdentityConflict, IntegrityError) as exc:
            await session.rollback()
            raise HTTPException(status_code=409, detail="SSO identity cannot be linked") from exc
        return {"mode": "link"}
    if transaction["mode"] == "activate":
        if identity.verified_email is None:
            raise HTTPException(status_code=403, detail="Verified email required")
        accounts, _ = account_service(session)
        try:
            user = await accounts.activate_verified_identity(transaction["activation"], identity.verified_email)
            await link_identity(repository, user.id, identity)
            await session.commit()
        except (AccountError, SsoIdentityConflict, IntegrityError) as exc:
            await session.rollback()
            raise HTTPException(status_code=409, detail="Account activation failed") from exc
        return {"mode": "activate"}
    await users.lock_auth()
    accounts, _ = account_service(session)
    user_id = await sso_login_user(repository, accounts, identity)
    if user_id is None:
        raise HTTPException(status_code=403, detail="SSO identity is not linked")
    try:
        await service.sso_user(user_id)
        await session.commit()
    except (IdentityError, IntegrityError) as exc:
        await session.rollback()
        raise HTTPException(status_code=401, detail="Account unavailable") from exc
    user = users.loaded_user(user_id)
    if native is not None:
        code = issue_native_code(str(user_id), user.token_version, native["challenge"], native["client"])
        return {"mode": "native", "code": code, "return_uri": native["return_uri"], "client": native["client"]}
    return {"mode": "login", "token_type": "bearer", "scope": "configuration",
            "access_token": create_token(user, "access", "configuration", "sso")}


async def _redeem_native_code(payload: ExchangeRequest, session: Session, client: str):
    try:
        code = read_native_code(payload.code)
        user_id = UUID(code["sub"])
        version = code["version"]
    except (jwt.PyJWTError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="SSO code invalid") from exc
    if code.get("client", "native") != client or type(version) is not int \
            or not hmac.compare_digest(code.get("challenge", ""), pkce_challenge(payload.code_verifier)):
        raise HTTPException(status_code=401, detail="SSO code invalid")
    service, users = identity_management(session)
    try:
        await service.sso_user(user_id)
    except IdentityError as exc:
        raise HTTPException(status_code=401, detail="Account unavailable") from exc
    user = users.loaded_user(user_id)
    if user.token_version != version:
        raise HTTPException(status_code=401, detail="SSO code invalid")
    return user


@router.post("/native/exchange")
async def native_exchange(payload: ExchangeRequest, response: Response, session: Session):
    response.headers["Cache-Control"] = "no-store"
    user = await _redeem_native_code(payload, session, "native")
    return {"token_type": "bearer", "scope": "configuration",
            "access_token": create_token(user, "access", "configuration", "sso")}


@router.post("/rag/exchange")
async def rag_exchange(payload: ExchangeRequest, response: Response, session: Session):
    response.headers["Cache-Control"] = "no-store"
    user = await _redeem_native_code(payload, session, "rag")
    return {"token_type": "bearer", "scope": "execution",
            "access_token": create_token(user, "access", "execution", "sso")}


@router.get("/bindings")
async def bindings(request: Request, response: Response, session: Session):
    user = await _actor(request, session)
    response.headers["Cache-Control"] = "no-store"
    issuers = await sso_repository(session).issuers(user.id)
    return [{"id": provider.id, "name": provider.name, "linked": provider.issuer in issuers}
            for provider in (await _providers(session)).values()]


@router.delete("/bindings/{provider_id}", status_code=204)
async def unlink(provider_id: str, request: Request, session: Session):
    user = await _actor(request, session)
    provider = (await _providers(session)).get(provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="SSO provider unavailable")
    await sso_repository(session).unlink(user.id, provider.issuer)
    await session.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


class ProviderWrite(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,31}$")
    name: str = Field(min_length=1, max_length=80)
    issuer: str = Field(min_length=1, max_length=512)
    client_id: str = Field(min_length=1, max_length=512)
    client_secret: SecretStr | None = Field(default=None, min_length=1, max_length=4096)
    token_auth_method: Literal["client_secret_basic", "client_secret_post"] = "client_secret_basic"
    pkce_s256_supported: bool = False
    trust_email_claim: bool = False
    is_enabled: bool = True


def _provider_read(provider: Provider, *, enabled: bool, source: str) -> dict:
    return {
        **provider.model_dump(exclude={"client_secret"}),
        "is_enabled": enabled, "source": source,
    }


@router.get("/admin/providers")
async def admin_providers(response: Response, session: Session, actor: CurrentUser):
    require_admin(actor)
    response.headers["Cache-Control"] = "no-store"
    try:
        environment = sso_gateway().providers()
        items = [_provider_read(provider, enabled=True, source="environment") for provider in environment.values()]
        items.extend(_provider_read(stored_provider(row), enabled=row.is_enabled, source="database")
                     for row in await provider_rows(session))
        return {"providers": items, "redirect_uri": settings.SSO_REDIRECT_URI}
    except SsoProviderError as exc:
        logger.error("SSO provider configuration is invalid")
        raise HTTPException(status_code=503, detail="SSO configuration unavailable") from exc


async def _save_provider(payload: ProviderWrite, session: Session, *, editing: bool) -> dict:
    row = await locked_provider_row(session, payload.id)
    if editing and row is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado o gestionado mediante el entorno.")
    if not editing and row is not None:
        raise HTTPException(status_code=409, detail="El identificador del proveedor ya existe.")
    if row is not None and row.issuer != payload.issuer:
        raise HTTPException(status_code=409, detail="El issuer no puede cambiar: crea otro proveedor para conservar las identidades vinculadas.")
    try:
        environment = sso_gateway().providers()
        if payload.id in environment or any(item.issuer == payload.issuer for item in environment.values()):
            raise HTTPException(status_code=409, detail="El proveedor ya está configurado mediante el entorno.")
        secret = payload.client_secret
        if secret is None:
            if row is None:
                raise HTTPException(status_code=422, detail="El secreto del cliente es obligatorio.")
            secret = stored_provider(row).client_secret
        provider = Provider.model_validate({
            **payload.model_dump(exclude={"is_enabled", "client_secret"}), "client_secret": secret,
        })
        validate_provider(provider)
    except SsoProviderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if row is None:
        row = IdentityProvider(id=payload.id)
        session.add(row)
    for key, value in provider.model_dump(exclude={"id", "client_secret"}).items():
        setattr(row, key, value)
    row.encrypted_secret = encrypt_secret(secret.get_secret_value())
    row.is_enabled = payload.is_enabled
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="El identificador o issuer del proveedor ya existe.") from exc
    return _provider_read(provider, enabled=row.is_enabled, source="database")


@router.post("/admin/providers", status_code=201)
async def create_provider(payload: ProviderWrite, response: Response, session: Session, actor: CurrentUser):
    require_admin(actor)
    response.headers["Cache-Control"] = "no-store"
    return await _save_provider(payload, session, editing=False)


@router.put("/admin/providers/{provider_id}")
async def update_provider(provider_id: str, payload: ProviderWrite, response: Response, session: Session, actor: CurrentUser):
    require_admin(actor)
    response.headers["Cache-Control"] = "no-store"
    if provider_id != payload.id:
        raise HTTPException(status_code=422, detail="El identificador no puede cambiar.")
    return await _save_provider(payload, session, editing=True)
