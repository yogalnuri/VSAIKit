"""HTTP adapter to the Argos backend identity API, used only by the console SSO login."""

import httpx

from app.application.console_access import (
    IdentityUnavailable, InvalidCredentials, PasswordChangeRequired, SsoFailed, SsoProvider,
)


class BackendIdentityGateway:
    def __init__(self, base_url: str, timeout: float = 10.0, client: httpx.Client | None = None):
        self._client = client or httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)

    def sso_providers(self) -> list[SsoProvider]:
        items = self._request("GET", "/auth/sso/providers")
        return [SsoProvider(id=item["id"], name=item["name"]) for item in items]

    def sso_start(self, provider_id: str, code_challenge: str, return_uri: str) -> str:
        body = {
            "provider": provider_id, "mode": "login", "client": "rag",
            "code_challenge": code_challenge, "return_uri": return_uri,
        }
        response = self._send("POST", "/auth/sso/start", json=body)
        if response.status_code in (400, 404):
            raise SsoFailed("El proveedor de acceso no está disponible.")
        url = self._parse(response).get("authorization_url")
        if not url:
            raise IdentityUnavailable("El backend de Argos no devolvió una URL de acceso.")
        return url

    def password_login(self, email: str, password: str) -> str:
        response = self._send("POST", "/auth/login", json={"email": email, "password": password})
        if response.status_code == 401:
            raise InvalidCredentials("Email o contraseña incorrectos.")
        body = self._parse(response)
        if body.get("password_change_required"):
            raise PasswordChangeRequired("Debes cambiar la contraseña en Argos antes de entrar.")
        token = body.get("access_token")
        if not token:
            raise IdentityUnavailable("El backend de Argos no devolvió una sesión válida.")
        return token

    def sso_exchange(self, code: str, code_verifier: str) -> str:
        response = self._send("POST", "/auth/sso/rag/exchange", json={"code": code, "code_verifier": code_verifier})
        if response.status_code == 401:
            raise SsoFailed("El acceso con SSO no es válido o ha caducado.")
        token = self._parse(response).get("access_token")
        if not token:
            raise IdentityUnavailable("El backend de Argos no devolvió una sesión válida.")
        return token

    def accessible_project_ids(self, session_token: str) -> list[str]:
        projects = self._request("GET", "/projects", token=session_token)
        return [project["id"] for project in projects]

    def rag_token(self, session_token: str, project_id: str) -> str | None:
        response = self._send("POST", f"/projects/{project_id}/rag-token", token=session_token)
        if response.status_code in (403, 404):
            return None
        return self._parse(response).get("token")

    def _request(self, method: str, path: str, *, token: str | None = None, json: dict | None = None):
        return self._parse(self._send(method, path, token=token, json=json))

    def _send(self, method: str, path: str, *, token: str | None = None, json: dict | None = None) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            return self._client.request(method, path, headers=headers, json=json)
        except httpx.HTTPError as exc:
            raise IdentityUnavailable("No se pudo contactar con el backend de Argos.") from exc

    @staticmethod
    def _parse(response: httpx.Response):
        if response.status_code >= 400:
            raise IdentityUnavailable("El backend de Argos no está disponible o rechazó la petición.")
        return response.json()
