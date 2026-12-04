from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore", env_file=Path(__file__).resolve().parents[3] / ".env", env_file_encoding="utf-8"
    )

    PROJECT_NAME: str = "AI Delivery Control Plane"
    DATABASE_URL: str
    API_V1_STR: str = "/api/v1"
    JWT_SECRET_KEY: str = Field(min_length=1)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=1440, gt=0)
    IDENTITY_ENABLED: bool = False
    IDENTITY_ALLOW_INITIAL_ADMINISTRATOR: bool = False
    OLLAMA_API_BASE: str = "http://host.docker.internal:11434"
    GROQ_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: SecretStr = SecretStr("")
    LANGFUSE_HOST: str = "https://cloud.langfuse.com"


settings = Settings()
