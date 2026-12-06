"""Model routing invariants independent of the provider SDK."""

from typing import Protocol

from app.domain.errors import LLMGatewayError


class ModelRoute(Protocol):
    provider: str
    model_identifier: str
    is_available: bool | None


def validate_model_route(model: ModelRoute) -> None:
    if model.is_available is False:
        raise LLMGatewayError("The configured model is no longer available in its catalog")
    if model.provider in ("groq", "gemini", "openrouter"):
        if not model.model_identifier.startswith(f"{model.provider}/"):
            raise LLMGatewayError("Model identifier does not match the configured provider")
    elif model.provider == "ollama":
        if not model.model_identifier.startswith(("ollama/", "ollama_chat/")):
            raise LLMGatewayError("Model identifier does not match the configured provider")
    elif model.provider == "lmstudio":
        if not model.model_identifier.startswith("openai/"):
            raise LLMGatewayError("Model identifier does not match the configured provider")


def allows_unpriced_model(model: ModelRoute) -> bool:
    return model.provider in ("ollama", "lmstudio") or model.model_identifier.endswith(":free")
