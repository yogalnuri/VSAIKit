from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment configuration, read with the RAG_ prefix."""

    model_config = SettingsConfigDict(env_prefix="RAG_", extra="ignore")

    ID: str
    PROJECT_ID: str
    TOKEN_PUBLIC_KEY: str
