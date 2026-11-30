from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import litellm
import pytest

from app.core.config import settings
from app.domain.errors import LLMGatewayError
from app.models import LLMModelConfig
from app.services.llm_gateway import LLMGateway


def model(provider="groq", identifier="groq/test"):
    return LLMModelConfig(
        name="test", provider=provider, model_identifier=identifier,
        temperature=0.1, max_tokens=123,
    )


def response():
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="answer"))],
        usage=SimpleNamespace(prompt_tokens=7, completion_tokens=3, total_tokens=10),
    )


@pytest.mark.asyncio
async def test_gateway_passes_model_parameters_and_extracts_response(monkeypatch):
    result = response()
    completion = AsyncMock(return_value=result)
    cost = Mock(return_value=0.012)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    monkeypatch.setattr(litellm, "acompletion", completion)
    monkeypatch.setattr(litellm, "completion_cost", cost)
    messages = [{"role": "user", "content": "hello"}]
    response_format = {"type": "json_object"}
    actual = await LLMGateway().generate(model(), messages, response_format)
    completion.assert_awaited_once_with(
        model="groq/test", messages=messages, temperature=0.1, max_tokens=123,
        response_format=response_format,
    )
    cost.assert_called_once_with(completion_response=result)
    assert actual == {
        "content": "answer", "prompt_tokens": 7, "completion_tokens": 3,
        "total_tokens": 10, "cost": 0.012, "cost_usd": 0.012,
    }


@pytest.mark.asyncio
async def test_local_and_free_cost_fallback_does_not_hide_paid_pricing_failure(monkeypatch):
    completion = AsyncMock(return_value=response())
    monkeypatch.setattr(litellm, "acompletion", completion)
    monkeypatch.setattr(litellm, "completion_cost", Mock(side_effect=litellm.ModelNotMappedError("unknown")))
    result = await LLMGateway().generate(model("ollama", "ollama/custom"), [])
    assert result["cost_usd"] == 0.0
    assert completion.await_args.kwargs["api_base"] == settings.OLLAMA_API_BASE
    assert (await LLMGateway().generate(model("openrouter", "openrouter/model:free"), []))["cost_usd"] == 0.0
    with pytest.raises(LLMGatewayError, match="Pricing is unavailable"):
        await LLMGateway().generate(model(), [])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exception", "message"),
    [
        (litellm.AuthenticationError("error", "groq", "test"), "authentication"),
        (litellm.RateLimitError("error", "groq", "test"), "rate limit"),
        (litellm.APIConnectionError("error", "groq", "test"), "connect"),
    ],
)
async def test_provider_errors_are_translated(monkeypatch, exception, message):
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(side_effect=exception))
    with pytest.raises(LLMGatewayError, match=message):
        await LLMGateway().generate(model(), [])


@pytest.mark.asyncio
async def test_gateway_rejects_missing_usage(monkeypatch):
    incomplete = response()
    incomplete.usage.total_tokens = None
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(return_value=incomplete))
    with pytest.raises(LLMGatewayError, match="token usage"):
        await LLMGateway().generate(model(), [])


@pytest.mark.asyncio
async def test_gateway_uses_configured_key_only_for_matching_provider(monkeypatch):
    completion = AsyncMock(return_value=response())
    monkeypatch.setattr(litellm, "acompletion", completion)
    monkeypatch.setattr(litellm, "completion_cost", Mock(return_value=0.0))
    monkeypatch.setattr(settings, "GROQ_API_KEY", "test-key")
    await LLMGateway().generate(model(), [])
    assert completion.await_args.kwargs["api_key"] == "test-key"
    with pytest.raises(LLMGatewayError, match="does not match"):
        await LLMGateway().generate(model("groq", "openrouter/example"), [])
    assert completion.await_count == 1


@pytest.mark.asyncio
async def test_gateway_serializes_tool_calls_without_text(monkeypatch):
    result = litellm.ModelResponse(
        choices=[{"message": {"role": "assistant", "content": None, "tool_calls": [
            {"id": "call-1", "type": "function",
             "function": {"name": "mcp_0", "arguments": "{}"}}
        ]}}],
        usage={"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
    )
    completion = AsyncMock(return_value=result)
    monkeypatch.setattr(litellm, "acompletion", completion)
    monkeypatch.setattr(litellm, "completion_cost", Mock(return_value=0.0))
    tools = [{"type": "function", "function": {"name": "mcp_0", "parameters": {}}}]
    actual = await LLMGateway().generate(model(), [], tools=tools)
    assert actual["content"] is None
    assert actual["tool_calls"][0]["function"] == {"name": "mcp_0", "arguments": "{}"}
    assert completion.await_args.kwargs["tools"] == tools
