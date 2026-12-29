"""HTTP adapter: routes and bearer-token dependencies. Business rules live in the application layer."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.application.ingestion import EmptyDocument
from app.application.use_cases import authorize
from app.domain.access import AccessLevel, RagPrincipal
from app.domain.documents import UnsupportedDocument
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


class DocumentIn(BaseModel):
    source_name: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=5_000_000)


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=5, ge=1, le=50)


@router.post("/v1/documents", status_code=status.HTTP_201_CREATED)
def ingest_document(
    body: DocumentIn,
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("write"))],
) -> dict[str, int | str]:
    try:
        chunks = request.app.state.ingest(body.source_name, body.content)
    except (UnsupportedDocument, EmptyDocument) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return {"source_name": body.source_name, "chunks": chunks}


@router.post("/v1/search")
def search(
    body: SearchIn,
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("read"))],
) -> dict[str, list[dict]]:
    hits = request.app.state.search(body.query, body.limit)
    return {"results": [
        {"source_name": h.source_name, "chunk_index": h.chunk_index, "content": h.content, "score": h.score}
        for h in hits
    ]}


@router.post("/v1/reindex")
def reindex(
    request: Request,
    _: Annotated[RagPrincipal, Depends(require_principal("write"))],
) -> dict[str, int]:
    return {"sources": request.app.state.reindex()}
