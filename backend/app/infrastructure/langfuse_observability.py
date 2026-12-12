import logging
from contextlib import contextmanager
from typing import Any, Iterator
from urllib.parse import urlsplit
from uuid import UUID

from langfuse import Langfuse, LangfuseGeneration
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

from app.core.config import settings

logger = logging.getLogger(__name__)
_client: Langfuse | None = None


def initialize_langfuse() -> None:
    global _client
    public_key = settings.LANGFUSE_PUBLIC_KEY.strip()
    secret_key = settings.LANGFUSE_SECRET_KEY.get_secret_value()
    if not public_key:
        if secret_key:
            raise RuntimeError("LANGFUSE_PUBLIC_KEY is required when LANGFUSE_SECRET_KEY is set")
        return
    if not secret_key:
        raise RuntimeError("LANGFUSE_SECRET_KEY is required when LANGFUSE_PUBLIC_KEY is set")
    host = urlsplit(settings.LANGFUSE_HOST)
    if (host.scheme != "https" or not host.hostname or host.username or host.password
            or host.query or host.fragment):
        raise RuntimeError("LANGFUSE_HOST must be an HTTPS URL without credentials or query")
    provider = TracerProvider(resource=Resource({"service.name": "argos-llm-observability"}))
    _client = Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        base_url=settings.LANGFUSE_HOST,
        tracer_provider=provider,
        environment="argos",
        release="argos",
    )


def shutdown_langfuse() -> None:
    global _client
    client, _client = _client, None
    if client is not None:
        try:
            client.shutdown()
        except Exception as exc:
            logger.warning("Langfuse shutdown failed (%s)", type(exc).__name__)


def _update(observation: LangfuseGeneration | None, **kwargs: Any) -> None:
    if observation is not None:
        try:
            observation.update(**kwargs)
        except Exception as exc:
            logger.warning("Langfuse observation update failed (%s)", type(exc).__name__)


@contextmanager
def observe_generation(
    execution_id: UUID | None, role: str | None, provider: str
) -> Iterator[LangfuseGeneration | None]:
    observation = None
    client = _client
    if client is not None:
        try:
            trace_id = client.create_trace_id(seed=str(execution_id)) if execution_id else client.create_trace_id()
            safe_role = role if role in {"router", "subagente_tipo_1", "subagente_tipo_2"} else "llm"
            safe_provider = provider if provider in {"groq", "gemini", "openrouter", "ollama"} else "other"
            observation = client.start_observation(
                name=safe_role,
                as_type="generation",
                trace_context={"trace_id": trace_id},
                model=safe_provider,
            )
        except Exception as exc:
            logger.warning("Langfuse observation start failed (%s)", type(exc).__name__)
    try:
        yield observation
    except BaseException:
        _update(observation, level="ERROR", status_message="LLM request failed")
        raise
    finally:
        if observation is not None:
            try:
                observation.end()
            except Exception as exc:
                logger.warning("Langfuse observation end failed (%s)", type(exc).__name__)


def record_usage(observation: LangfuseGeneration | None, result: dict[str, Any]) -> None:
    _update(
        observation,
        usage_details={
            "input": result["prompt_tokens"],
            "output": result["completion_tokens"],
            "total": result["total_tokens"],
        },
        cost_details={"total": result["cost_usd"]},
    )
