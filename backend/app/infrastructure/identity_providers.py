"""Resolve environment and persisted OIDC providers without exposing credentials."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.identity.models import IdentityProvider
from app.infrastructure.oidc import OidcError, Provider, _url


def validate_provider(provider: Provider) -> None:
    _url(provider.issuer)
    if provider.issuer.endswith("/") or not provider.client_secret.get_secret_value().strip():
        raise OidcError("El issuer no debe terminar en / y el secreto no puede estar vacío.")
    _url(settings.SSO_REDIRECT_URI, local=True)


def _cipher() -> Fernet:
    key = hashlib.sha256(("oidc-provider-secret:" + settings.JWT_SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(value: str) -> str:
    return _cipher().encrypt(value.encode()).decode()


def stored_provider(row: IdentityProvider) -> Provider:
    try:
        secret = _cipher().decrypt(row.encrypted_secret.encode()).decode()
    except (InvalidToken, UnicodeError) as exc:
        raise OidcError("No se puede descifrar la configuración del proveedor OIDC.") from exc
    return Provider(
        id=row.id, name=row.name, issuer=row.issuer, client_id=row.client_id,
        client_secret=SecretStr(secret), token_auth_method=row.token_auth_method,
        pkce_s256_supported=row.pkce_s256_supported, trust_email_claim=row.trust_email_claim,
    )


async def locked_provider_row(session: AsyncSession, provider_id: str) -> IdentityProvider | None:
    return await session.scalar(
        select(IdentityProvider).where(IdentityProvider.id == provider_id).with_for_update()
    )


async def provider_rows(session: AsyncSession) -> list[IdentityProvider]:
    return list((await session.scalars(select(IdentityProvider).order_by(IdentityProvider.name))).all())


async def configured_providers(session: AsyncSession, environment: dict[str, Provider]) -> dict[str, Provider]:
    result = dict(environment)
    issuers = {provider.issuer for provider in environment.values()}
    for row in await provider_rows(session):
        if row.id in result or row.issuer in issuers:
            raise OidcError("Hay identificadores o issuers OIDC duplicados entre el entorno y la base de datos.")
        issuers.add(row.issuer)
        if row.is_enabled:
            provider = stored_provider(row)
            validate_provider(provider)
            result[row.id] = provider
    return result
