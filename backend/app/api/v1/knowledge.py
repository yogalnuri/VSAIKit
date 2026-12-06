import json
from pathlib import PurePath
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.datastructures import UploadFile

from app.api.deps import get_current_user, get_db
from app.domain.authorization import UserRole
from app.identity.api import current_user
from app.identity.workflow_access import identity_bearer, reject_identity_mode
from app.services.rag_service import EmbeddingError, RAGService

router = APIRouter(
    prefix="/knowledge", tags=["knowledge"],
    dependencies=[Depends(reject_identity_mode), Depends(get_current_user)],
)
# Sustituye al router legacy en el modo de identidad.
identity_router = APIRouter(prefix="/knowledge", tags=["knowledge"])
DB = Annotated[AsyncSession, Depends(get_db)]
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024


class IdentityKnowledgeAccess:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], token: str):
        self._sessions = sessions
        self._token = token

    async def require(self) -> None:
        async with self._sessions() as session:
            user = await current_user(session, self._token)
            if user.role != UserRole.ADMINISTRATOR:
                raise HTTPException(status_code=403, detail="Operation not authorized")


async def strict_knowledge_access(
    request: Request, token: Annotated[str, Depends(identity_bearer)],
) -> IdentityKnowledgeAccess:
    sessions = getattr(request.app.state, "identity_sessions", None)
    if not callable(sessions):
        raise HTTPException(status_code=503, detail="Identity service unavailable")
    access = IdentityKnowledgeAccess(sessions, token)
    await access.require()
    return access


KnowledgeAccess = Annotated[IdentityKnowledgeAccess, Depends(strict_knowledge_access)]


def get_knowledge_service(session: DB) -> RAGService:
    return RAGService(session)


KnowledgeService = Annotated[RAGService, Depends(get_knowledge_service)]


class TextDocument(BaseModel):
    source_name: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)


class IngestResult(BaseModel):
    source_name: str
    chunks_created: int


class SearchResult(BaseModel):
    id: UUID
    source_name: str
    content: str
    metadata_json: dict
    score: float


@router.post(
    "/ingest",
    response_model=IngestResult,
    status_code=status.HTTP_201_CREATED,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": TextDocument.model_json_schema()},
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                },
            },
        }
    },
)
async def ingest(request: Request, service: KnowledgeService) -> IngestResult:
    return await _ingest(request, service)


async def _ingest(
    request: Request, service: RAGService, access: IdentityKnowledgeAccess | None = None,
) -> IngestResult:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if content_type == "application/json":
        try:
            document = TextDocument.model_validate(await request.json())
        except (json.JSONDecodeError, UnicodeDecodeError, ValidationError) as exc:
            raise HTTPException(status_code=422, detail="Invalid text document") from exc
        if len(document.content.encode("utf-8")) > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail="Document exceeds 2 MiB")
    elif content_type == "multipart/form-data":
        async with request.form() as form:
            upload = form.get("file")
            if not isinstance(upload, UploadFile) or not upload.filename:
                raise HTTPException(status_code=422, detail="A file is required")
            if PurePath(upload.filename).suffix.lower() not in {".md", ".txt"}:
                raise HTTPException(status_code=422, detail="Only .md and .txt files are supported")
            data = await upload.read(MAX_DOCUMENT_BYTES + 1)
            if len(data) > MAX_DOCUMENT_BYTES:
                raise HTTPException(status_code=413, detail="Document exceeds 2 MiB")
            try:
                content = data.decode("utf-8")
                document = TextDocument(source_name=upload.filename, content=content)
            except (UnicodeDecodeError, ValidationError) as exc:
                raise HTTPException(status_code=422, detail="Invalid UTF-8 document") from exc
    else:
        raise HTTPException(status_code=415, detail="Use JSON or multipart/form-data")

    if access is not None:
        await access.require()
    try:
        count = await service.ingest_document(document.source_name, document.content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except EmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return IngestResult(source_name=document.source_name, chunks_created=count)


@router.get("/search", response_model=list[SearchResult])
async def search(
    service: KnowledgeService,
    q: Annotated[str, Query(min_length=1, max_length=10000)],
    top_k: Annotated[int, Query(ge=1, le=100)] = 5,
) -> list[dict]:
    return await _search(service, q, top_k)


async def _search(service: RAGService, q: str, top_k: int) -> list[dict]:
    try:
        return await service.search_similar(q, top_k)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except EmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.delete("/{source_name:path}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(source_name: str, service: KnowledgeService) -> None:
    await _delete_source(source_name, service)


async def _delete_source(source_name: str, service: RAGService) -> None:
    if not await service.delete_source(source_name):
        raise HTTPException(status_code=404, detail="Source not found")


@identity_router.post(
    "/ingest", response_model=IngestResult, status_code=status.HTTP_201_CREATED,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": TextDocument.model_json_schema()},
                "multipart/form-data": {
                    "schema": {
                        "type": "object", "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                },
            },
        }
    },
)
async def identity_ingest(request: Request, service: KnowledgeService, access: KnowledgeAccess) -> IngestResult:
    return await _ingest(request, service, access)


@identity_router.get("/search", response_model=list[SearchResult])
async def identity_search(
    service: KnowledgeService, access: KnowledgeAccess,
    q: Annotated[str, Query(min_length=1, max_length=10000)],
    top_k: Annotated[int, Query(ge=1, le=100)] = 5,
) -> list[dict]:
    await access.require()
    return await _search(service, q, top_k)


@identity_router.delete("/{source_name:path}", status_code=status.HTTP_204_NO_CONTENT)
async def identity_delete_source(source_name: str, service: KnowledgeService, access: KnowledgeAccess) -> None:
    await access.require()
    await _delete_source(source_name, service)
