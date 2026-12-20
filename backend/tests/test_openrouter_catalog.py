import httpx
import pytest

from app.infrastructure.openrouter_catalog import OpenRouterCatalogError, fetch_models_for_provider

pytestmark = pytest.mark.asyncio


def _transport(payload=None, status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=payload)

    return httpx.MockTransport(handler)


async def test_filters_models_by_vendor_prefix():
    payload = {"data": [
        {"id": "openai/gpt-4o", "name": "GPT-4o", "context_length": 128000},
        {"id": "anthropic/claude-3.5-sonnet", "name": "Claude", "context_length": None},
        {"id": "openai/o3", "context_length": "bad"},
    ]}

    models = await fetch_models_for_provider("openai", transport=_transport(payload))

    assert [model["id"] for model in models] == ["openai/gpt-4o", "openai/o3"]
    assert models[1]["name"] == "openai/o3"
    assert models[1]["context_length"] is None


async def test_openrouter_lists_whole_public_catalog():
    payload = {"data": [{"id": "meta/llama-3"}, {"id": "openai/gpt-4o"}]}

    models = await fetch_models_for_provider("openrouter", transport=_transport(payload))

    assert [model["id"] for model in models] == ["meta/llama-3", "openai/gpt-4o"]


async def test_provider_without_mapping_returns_none():
    assert await fetch_models_for_provider("ollama", transport=_transport({"data": []})) is None


async def test_upstream_failure_raises_catalog_error():
    with pytest.raises(OpenRouterCatalogError):
        await fetch_models_for_provider("anthropic", transport=_transport(status=500))
