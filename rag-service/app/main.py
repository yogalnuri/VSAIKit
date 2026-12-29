"""Composition root: wires settings, the token verifier and the HTTP router."""

from fastapi import FastAPI

from app.infrastructure.jwt_token_verifier import JwtTokenVerifier
from app.infrastructure.settings import Settings
from app.presentation.api import router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Argos RAG", version="0.1.0")
    app.state.model_ready = False
    app.state.token_verifier = JwtTokenVerifier(
        public_key=settings.TOKEN_PUBLIC_KEY,
        rag_id=settings.ID,
        project_id=settings.PROJECT_ID,
    )
    app.include_router(router)
    return app
