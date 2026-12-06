import json
from typing import Any

import httpx

from app.core.config import Settings
from app.domain.model_catalog import (
    CatalogEntry, CatalogSource, ModelCatalogError, catalog_identifier, catalog_name, catalog_objects,
    openrouter_entries,
)


class HttpModelCatalogReader:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def _get(
        self, client: httpx.AsyncClient, url: str, *, token: str = "", body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            response = await client.request("POST" if body is not None else "GET", url, headers=headers, json=body)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ModelCatalogError(
                f"Model inventory server returned HTTP {exc.response.status_code}", exc.response.status_code,
            ) from exc
        except httpx.RequestError as exc:
            raise ModelCatalogError("Unable to connect to the model inventory server") from exc
        if len(response.content) > 16 * 1024 * 1024:
            raise ModelCatalogError("Model inventory exceeds 16 MiB")
        try:
            payload = response.json()
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ModelCatalogError("Model inventory server returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise ModelCatalogError("Model inventory must be a JSON object")
        return payload

    async def read(self, source: CatalogSource) -> tuple[dict[str, Any], list[CatalogEntry]]:
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
            entries: list[CatalogEntry] = []
            if source == CatalogSource.OPENROUTER:
                payload = await self._get(client, "https://openrouter.ai/api/v1/models")
                entries = openrouter_entries(payload)
            elif source == CatalogSource.OLLAMA:
                base = self.settings.OLLAMA_API_BASE.rstrip("/")
                payload = await self._get(client, base + "/api/tags")
                details: dict[str, Any] = {}
                for item in catalog_objects(payload, "models"):
                    identifier = catalog_identifier(item, "name")
                    if item.get("remote_host") or item.get("remote_model"):
                        continue
                    info = await self._get(client, base + "/api/show", body={"model": identifier})
                    details[identifier] = info
                    capabilities = info.get("capabilities")
                    if capabilities is not None and (
                        not isinstance(capabilities, list) or not all(isinstance(value, str) for value in capabilities)
                    ):
                        raise ModelCatalogError("Invalid Ollama model capabilities")
                    if capabilities is None or "completion" in capabilities:
                        entries.append(CatalogEntry(
                            identifier, "ollama_chat/" + identifier, {"catalog": item, "details": info},
                            name=catalog_name(item, "name"),
                        ))
                payload = {"response": payload, "model_details": details}
            else:
                base = self.settings.LMSTUDIO_API_BASE.rstrip("/")
                token = self.settings.LMSTUDIO_API_KEY.get_secret_value()
                legacy = False
                try:
                    payload = await self._get(client, base + "/api/v1/models", token=token)
                except ModelCatalogError as exc:
                    if exc.http_status != 404:
                        raise
                    legacy = True
                    payload = await self._get(client, base + "/api/v0/models", token=token)
                for item in catalog_objects(payload, "data" if legacy else "models"):
                    identifier = catalog_identifier(item, "id" if legacy else "key")
                    if item.get("type") in ("llm", "vlm"):
                        entries.append(CatalogEntry(
                            identifier, "openai/" + identifier, item,
                            name=identifier if legacy else catalog_name(item, "display_name"),
                        ))
            if len({entry.external_id for entry in entries}) != len(entries):
                raise ModelCatalogError("Model inventory contains duplicate identifiers")
            return payload, entries
