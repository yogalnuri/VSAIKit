from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore", env_file=Path(__file__).resolve().parents[2] / ".env", env_file_encoding="utf-8"
    )

    PROJECT_NAME: str = "AI Delivery Control Plane"
    DATABASE_URL: str
    API_V1_STR: str = "/api/v1"
    JWT_SECRET_KEY: str = Field(min_length=1)
    JWT_ALGORITHM: str = "HS256"
    RAG_TOKEN_PRIVATE_KEY: SecretStr = SecretStr("")
    RAG_TOKEN_KEY_ID: str = Field(default="argos-rag-1", min_length=1)
    RAG_TOKEN_TTL_MINUTES: int = Field(default=15, gt=0, le=60)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=1, gt=0)
    IDENTITY_ALLOW_INITIAL_ADMINISTRATOR: bool = False
    SSO_PROVIDERS_JSON: SecretStr = SecretStr("[]")
    SSO_REDIRECT_URI: str = ""
    # Comma-separated callback URLs of RAG consoles allowed to receive SSO codes.
    SSO_RAG_RETURN_URIS: str = ""
    INVITATION_DELIVERY_MODE: Literal["smtp", "local"] = "smtp"
    INVITATION_WEB_URL: str = ""
    SMTP_HOST: str = ""
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: SecretStr = SecretStr("")
    SMTP_FROM: str = ""
    OLLAMA_API_BASE: str = "http://host.docker.internal:11434"
    LMSTUDIO_API_BASE: str = "http://host.docker.internal:1234"
    LMSTUDIO_API_KEY: SecretStr = SecretStr("")
    GROQ_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: SecretStr = SecretStr("")
    LANGFUSE_HOST: str = "https://cloud.langfuse.com"


settings = Settings()
