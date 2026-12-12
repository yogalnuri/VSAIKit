from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import litellm
import pytest
from langfuse import Langfuse
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import SecretStr

from app.core.config import settings
from app.domain.errors import LLMGatewayError
from app.services import langfuse_observability as observability
from app.services.llm_gateway import LLMGateway
from tests.test_llm_gateway import model, response


def test_langfuse_disabled_and_incomplete_configuration(monkeypatch):
    constructor = Mock()
    monkeypatch.setattr(observability, "Langfuse", constructor)
    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", "")
    monkeypatch.setattr(settings, "LANGFUSE_SECRET_KEY", SecretStr(""))
    observability.initialize_langfuse()
    constructor.assert_not_called()

    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", "pk-test")
    with pytest.raises(RuntimeError, match="LANGFUSE_SECRET_KEY"):
        observability.initialize_langfuse()
    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", "")
    monkeypatch.setattr(settings, "LANGFUSE_SECRET_KEY", SecretStr("sk-test"))
    with pytest.raises(RuntimeError, match="LANGFUSE_PUBLIC_KEY"):
        observability.initialize_langfuse()

    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setattr(settings, "LANGFUSE_HOST", "http://example.test")
    with pytest.raises(RuntimeError, match="HTTPS"):
        observability.initialize_langfuse()
    constructor.assert_not_called()


@pytest.mark.asyncio
async def test_langfuse_exports_only_safe_metrics_and_correlates_execution(monkeypatch):
    exporter = InMemorySpanExporter()
    public_key = f"pk-test-{uuid4()}"
    monkeypatch.setattr(settings, "LANGFUSE_PUBLIC_KEY", public_key)
    monkeypatch.setattr(settings, "LANGFUSE_SECRET_KEY", SecretStr("sk-test-not-real"))
    monkeypatch.setattr(settings, "LANGFUSE_HOST", "https://example.test")
    monkeypatch.setenv("LANGFUSE_TRACING_ENVIRONMENT", "PRIVATE_ENVIRONMENT")
    monkeypatch.setenv("LANGFUSE_RELEASE", "PRIVATE_RELEASE")
    monkeypatch.setattr(
        observability, "Langfuse", lambda **kwargs: Langfuse(span_exporter=exporter, **kwargs)
    )
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(return_value=response()))
    monkeypatch.setattr(litellm, "completion_cost", Mock(return_value=0.012))
    monkeypatch.setattr(settings, "GROQ_API_KEY", "PROVIDER_KEY_NEVER_EXPORT")
    observability.initialize_langfuse()
    execution_id = uuid4()
    try:
        unrelated = TracerProvider(resource=Resource({"service.name": "unrelated"}))
        with unrelated.get_tracer("unrelated").start_as_current_span("UNRELATED_SECRET"):
            for role in ("router", "subagente_tipo_2"):
                await LLMGateway().generate(
                    model(identifier="groq/PRIVATE_MODEL"),
                    [{"role": "user", "content": "PRIVATE_PROMPT_CODE"}],
                    tools=[{"type": "function", "function": {"name": "PRIVATE_TOOL"}}],
                    execution_id=execution_id,
                    role=role,
                )
            await LLMGateway().generate(
                model(provider="PRIVATE_PROVIDER", identifier="PRIVATE_MODEL"),
                [],
                execution_id=execution_id,
                role="PRIVATE_ROLE",
            )
            monkeypatch.setattr(litellm, "acompletion", AsyncMock(
                side_effect=litellm.AuthenticationError("PRIVATE_ERROR", "groq", "test")
            ))
            with pytest.raises(LLMGatewayError, match="authentication"):
                await LLMGateway().generate(model(), [], execution_id=execution_id, role="router")
        assert observability._client is not None
        observability._client.flush()
        spans = exporter.get_finished_spans()
        assert len(spans) == 4
        assert {span.name for span in spans} == {"router", "subagente_tipo_2", "llm"}
        assert len({span.context.trace_id for span in spans}) == 1
        assert f"{spans[0].context.trace_id:032x}" == Langfuse.create_trace_id(seed=str(execution_id))
        for span in spans:
            attributes = dict(span.attributes)
            assert attributes["langfuse.observation.model.name"] in {"groq", "other"}
            if "langfuse.observation.usage_details" in attributes:
                assert '"input": 7' in attributes["langfuse.observation.usage_details"]
                assert '"total": 0.012' in attributes["langfuse.observation.cost_details"]
            else:
                assert attributes["langfuse.observation.status_message"] == "LLM request failed"
            exported = span.to_json()
            for secret in ("PRIVATE_PROMPT_CODE", "PRIVATE_MODEL", "PRIVATE_TOOL",
                           "PROVIDER_KEY_NEVER_EXPORT", "sk-test-not-real", "UNRELATED_SECRET",
                           "PRIVATE_ERROR", "PRIVATE_PROVIDER", "PRIVATE_ROLE",
                           "PRIVATE_ENVIRONMENT", "PRIVATE_RELEASE", str(execution_id), "answer"):
                assert secret not in exported
    finally:
        observability.shutdown_langfuse()


@pytest.mark.asyncio
async def test_langfuse_failure_is_generic_and_observability_errors_do_not_block(monkeypatch, caplog):
    observation = Mock()
    client = Mock()
    client.create_trace_id.return_value = "12345678901234567890123456789012"
    client.start_observation.return_value = observation
    monkeypatch.setattr(observability, "_client", client)
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(
        side_effect=litellm.AuthenticationError("PRIVATE_ERROR", "groq", "test")
    ))
    with pytest.raises(LLMGatewayError, match="authentication"):
        await LLMGateway().generate(model(), [])
    observation.update.assert_called_once_with(level="ERROR", status_message="LLM request failed")
    observation.end.assert_called_once()

    observation.reset_mock()
    observation.update.side_effect = RuntimeError("PRIVATE_UPDATE_ERROR")
    observation.end.side_effect = RuntimeError("PRIVATE_END_ERROR")
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(return_value=response()))
    monkeypatch.setattr(litellm, "completion_cost", Mock(return_value=0.0))
    assert (await LLMGateway().generate(model(), []))["content"] == "answer"
    assert "Langfuse observation update failed" in caplog.text
    assert "Langfuse observation end failed" in caplog.text
    assert "PRIVATE_UPDATE_ERROR" not in caplog.text
    assert "PRIVATE_END_ERROR" not in caplog.text
    client.start_observation.side_effect = RuntimeError("PRIVATE_START_ERROR")
    assert (await LLMGateway().generate(model(), []))["content"] == "answer"
    assert "Langfuse observation start failed" in caplog.text
    assert "PRIVATE_START_ERROR" not in caplog.text
