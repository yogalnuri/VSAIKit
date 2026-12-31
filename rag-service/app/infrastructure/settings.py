from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment configuration, read with the RAG_ prefix."""

    model_config = SettingsConfigDict(env_prefix="RAG_", extra="ignore")

    ID: str
    PROJECT_ID: str
    TOKEN_PUBLIC_KEY: str
    DATABASE_URL: str = ""
    EMBEDDING_MODEL: str = "intfloat/multilingual-e5-small"
    EMBEDDING_DIMENSIONS: int = 384
    EMBEDDING_DEVICE: str = "cuda"
    EMBEDDING_PASSAGE_PREFIX: str = "passage: "
    EMBEDDING_QUERY_PREFIX: str = "query: "
    # API base of the Argos backend, used only to log in to the console.
    BACKEND_URL: str = "http://host.docker.internal:8001/api/v1"
    # Public origin of this RAG console; the backend returns SSO codes to its callback.
    PUBLIC_URL: str = "http://localhost:8100"
    CONSOLE_COOKIE_SECURE: bool = False
