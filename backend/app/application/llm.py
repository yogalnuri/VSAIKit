"""Model routing invariants independent of the provider SDK."""

from dataclasses import dataclass

from app.domain.errors import LLMGatewayError


@dataclass(frozen=True)
class LLMRoute:
    provider: str
    model_identifier: str
    temperature: float = 0.2
    max_tokens: int = 4096


def validate_model_route(model: LLMRoute) -> None:
    if model.provider in ("groq", "gemini", "openrouter"):
        if not model.model_identifier.startswith(f"{model.provider}/"):
            raise LLMGatewayError("Model identifier does not match the configured provider")
    elif model.provider == "ollama":
        if not model.model_identifier.startswith(("ollama/", "ollama_chat/")):
            raise LLMGatewayError("Model identifier does not match the configured provider")
    elif model.provider == "lmstudio":
        if not model.model_identifier.startswith("openai/"):
            raise LLMGatewayError("Model identifier does not match the configured provider")


def allows_unpriced_model(model: LLMRoute) -> bool:
    return model.provider in ("ollama", "lmstudio") or model.model_identifier.endswith(":free")
