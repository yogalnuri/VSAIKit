"""HTTP adapter: routes and bearer-token dependencies. Business rules live in the application layer."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.application.use_cases import authorize
from app.domain.access import AccessLevel, RagPrincipal
from app.domain.errors import RagAuthError

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


def require_principal(required: AccessLevel):
    async def dependency(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> RagPrincipal:
        try:
            return authorize(
                request.app.state.token_verifier,
                credentials.credentials if credentials else None,
                required,
            )
        except RagAuthError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    return dependency


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(request: Request) -> dict[str, str]:
    if not request.app.state.model_ready:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Modelo de embeddings no cargado.")
    return {"status": "ready"}


@router.get("/v1/status")
async def rag_status(principal: Annotated[RagPrincipal, Depends(require_principal("read"))]) -> dict[str, str]:
    return {"project_id": principal.project_id, "access_level": principal.access_level}
