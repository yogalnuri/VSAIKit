import logging
import json
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import SecretStr

from app.infrastructure import oidc


@pytest.mark.asyncio
async def test_oidc_token_error_logs_status_without_credentials_or_code(monkeypatch, caplog):
    provider = oidc.Provider(
        id="google", name="Google", issuer="https://idp.example",
        client_id="client", client_secret=SecretStr("private-secret"), pkce_s256_supported=True,
    )

    def idp(request):
        if request.url.path.endswith("openid-configuration"):
            return httpx.Response(200, json={
                "issuer": provider.issuer,
                "authorization_endpoint": "https://idp.example/authorize",
                "token_endpoint": "https://idp.example/token",
                "jwks_uri": "https://idp.example/keys",
            })
        return httpx.Response(400, text="private-secret authorization-code")

    monkeypatch.setattr(oidc, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(idp)))
    with caplog.at_level(logging.WARNING), pytest.raises(oidc.OidcError):
        await oidc.OidcGateway().exchange(
            provider, {"state": "expected", "verifier": "verifier"}, "expected", "authorization-code",
        )
    assert "token endpoint rejected provider google with HTTP 400" in caplog.text
    assert "private-secret" not in caplog.text
    assert "authorization-code" not in caplog.text


@pytest.mark.asyncio
async def test_oidc_invalid_state_is_diagnosed_without_logging_state(caplog):
    provider = oidc.Provider(
        id="google", name="Google", issuer="https://idp.example",
        client_id="client", client_secret=SecretStr("private-secret"),
    )
    with caplog.at_level(logging.WARNING), pytest.raises(oidc.OidcError):
        await oidc.OidcGateway().exchange(
            provider, {"state": "expected"}, "private-state", "authorization-code",
        )
    assert "Invalid SSO state" in caplog.text
    assert "private-state" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("offset, accepted", [(3, True), (20, False), (-20, False)])
async def test_oidc_id_token_allows_only_small_clock_skew(monkeypatch, offset, accepted):
    provider = oidc.Provider(
        id="google", name="Google", issuer="https://idp.example",
        client_id="client", client_secret=SecretStr("private-secret"), pkce_s256_supported=True,
    )
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
    public.update(kid="key", use="sig", alg="RS256")
    now = datetime.now(timezone.utc)
    issued = now + timedelta(seconds=offset if offset > 0 else -60)
    expires = now + timedelta(seconds=offset if offset < 0 else 60)
    token = jwt.encode({
        "iss": provider.issuer, "sub": "subject", "aud": provider.client_id, "iat": issued,
        "nbf": issued, "exp": expires, "nonce": "nonce",
    }, private, algorithm="RS256", headers={"kid": "key"})

    def idp(request):
        if request.url.path.endswith("openid-configuration"):
            return httpx.Response(200, json={
                "issuer": provider.issuer, "authorization_endpoint": "https://idp.example/authorize",
                "token_endpoint": "https://idp.example/token", "jwks_uri": "https://idp.example/keys",
            })
        if request.url.path == "/token":
            return httpx.Response(200, json={"id_token": token})
        return httpx.Response(200, json={"keys": [public]})

    monkeypatch.setattr(oidc, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(idp)))
    args = (provider, {"state": "state", "verifier": "verifier", "nonce": "nonce"}, "state", "code")
    if accepted:
        identity = await oidc.OidcGateway().exchange(*args)
        assert identity.subject == "subject"
    else:
        with pytest.raises(oidc.OidcError):
            await oidc.OidcGateway().exchange(*args)
