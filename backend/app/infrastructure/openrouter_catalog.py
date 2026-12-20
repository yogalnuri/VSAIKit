from typing import Any

import httpx

OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"

# OpenRouter model ids are "<vendor>/<model>". Only providers whose vendor
# prefix is unambiguous are mapped; the rest have no OpenRouter catalog.
VENDOR_PREFIX_BY_PROVIDER: dict[str, str] = {
    "openai": "openai",
    "anthropic": "anthropic",
    "google_ai_studio": "google",
}

# OpenRouter itself is a provider: its whole public catalog is listed.
ALL_MODELS_PROVIDERS = {"openrouter"}


class OpenRouterCatalogError(Exception):
    pass


async def fetch_models_for_provider(
    provider_kind: str, transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict[str, Any]] | None:
    """Return OpenRouter models for a provider, or None when it has no mapping."""
    prefix = VENDOR_PREFIX_BY_PROVIDER.get(provider_kind)
    if prefix is None and provider_kind not in ALL_MODELS_PROVIDERS:
        return None
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, transport=transport) as client:
            response = await client.get(OPENROUTER_MODELS_URL)
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise OpenRouterCatalogError("No se pudo obtener el catálogo de OpenRouter.") from exc
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise OpenRouterCatalogError("Respuesta de OpenRouter inválida.")
    models = []
    for item in data:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        if prefix is not None and not item["id"].startswith(f"{prefix}/"):
            continue
        context_length = item.get("context_length")
        models.append({
            "id": item["id"],
            "name": item.get("name") or item["id"],
            "context_length": context_length if type(context_length) is int else None,
        })
    return sorted(models, key=lambda model: model["id"])
