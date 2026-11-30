import logging
from typing import Any
from uuid import UUID

import litellm

from app.core.config import settings
from app.domain.errors import LLMGatewayError
from app.models import LLMModelConfig
from app.services.langfuse_observability import observe_generation, record_usage

logger = logging.getLogger(__name__)


class LLMGateway:
    async def generate(
        self,
        model_config: LLMModelConfig,
        messages: list[dict[str, Any]],
        response_format: dict[str, Any] | None = None,
        tools: list[dict[str, Any]] | None = None,
        *,
        execution_id: UUID | None = None,
        role: str | None = None,
    ) -> dict[str, Any]:
        with observe_generation(execution_id, role, model_config.provider) as observation:
            result = await self._generate(model_config, messages, response_format, tools)
            record_usage(observation, result)
            return result

    async def _generate(
        self,
        model_config: LLMModelConfig,
        messages: list[dict[str, Any]],
        response_format: dict[str, Any] | None,
        tools: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": model_config.model_identifier,
            "messages": messages,
            "temperature": model_config.temperature,
            "max_tokens": model_config.max_tokens,
            "response_format": response_format,
        }
        if tools:
            kwargs["tools"] = tools
        provider_keys = {
            "groq": settings.GROQ_API_KEY,
            "gemini": settings.GEMINI_API_KEY,
            "openrouter": settings.OPENROUTER_API_KEY,
        }
        if model_config.provider in provider_keys:
            if not model_config.model_identifier.startswith(f"{model_config.provider}/"):
                raise LLMGatewayError("Model identifier does not match the configured provider")
            api_key = provider_keys[model_config.provider]
            if api_key:
                kwargs["api_key"] = api_key
        if model_config.provider == "ollama":
            if not model_config.model_identifier.startswith(("ollama/", "ollama_chat/")):
                raise LLMGatewayError("Model identifier does not match the configured provider")
            kwargs["api_base"] = settings.OLLAMA_API_BASE

        try:
            response = await litellm.acompletion(**kwargs)
        except litellm.AuthenticationError as exc:
            raise LLMGatewayError("LLM provider authentication failed") from exc
        except litellm.RateLimitError as exc:
            raise LLMGatewayError("LLM provider rate limit exceeded") from exc
        except (litellm.APIConnectionError, litellm.Timeout, litellm.ServiceUnavailableError) as exc:
            raise LLMGatewayError("Unable to connect to the LLM provider") from exc
        except (
            litellm.APIError,
            litellm.BadRequestError,
            litellm.InternalServerError,
        ) as exc:
            raise LLMGatewayError("LLM provider request failed") from exc

        if not response.choices or response.usage is None:
            raise LLMGatewayError("LLM provider returned an incomplete response")
        content = response.choices[0].message.content
        tool_calls = getattr(response.choices[0].message, "tool_calls", None)
        usage = response.usage
        if (not isinstance(content, str) and not tool_calls) or not all(
            isinstance(value, int)
            for value in (usage.prompt_tokens, usage.completion_tokens, usage.total_tokens)
        ):
            raise LLMGatewayError("LLM provider returned incomplete content or token usage")
        try:
            cost = litellm.completion_cost(completion_response=response)
        except litellm.ModelNotMappedError as exc:
            if model_config.provider != "ollama" and not model_config.model_identifier.endswith(
                ":free"
            ):
                raise LLMGatewayError("Pricing is unavailable for the LLM model") from exc
            logger.warning(
                "Pricing unavailable for local or free model %s; using zero cost",
                model_config.model_identifier,
            )
            cost = 0.0
        result = {
            "content": content,
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens,
            "cost": cost,
            "cost_usd": cost,
        }
        if tool_calls:
            result["tool_calls"] = [
                call.model_dump(mode="json", exclude_none=True) for call in tool_calls
            ]
        return result
