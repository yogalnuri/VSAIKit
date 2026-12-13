import json
from pathlib import PurePath
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.datastructures import UploadFile

from app.api.deps import get_current_user, get_db
from app.application.knowledge import KnowledgeSource
from app.domain.authorization import AccessContext, UserRole
from app.domain.knowledge import KnowledgeForbidden, KnowledgeNotFound, KnowledgeScope
from app.composition import knowledge_policy
from app.identity.api import current_user
from app.identity.grants import authorize_resource
from app.identity.workflow_access import identity_bearer, reject_identity_mode
from app.services.rag_service import EmbeddingError, RAGService
from app.infrastructure.knowledge_publications import KnowledgePublicationStore, scope_id
from app.domain.publication import NoPublicationDraft, PublicationConflict


async def reject_legacy_project_scope(project_id: UUID | None = None, agent_id: UUID | None = None) -> None:
    if project_id is not None or agent_id is not None:
        raise HTTPException(status_code=403, detail="Project knowledge requires identity authorization")


router = APIRouter(
    prefix="/knowledge", tags=["knowledge"],
    dependencies=[Depends(reject_identity_mode), Depends(get_current_user), Depends(reject_legacy_project_scope)],
)
# Sustituye al router legacy en el modo de identidad.
identity_router = APIRouter(prefix="/knowledge", tags=["knowledge"])
DB = Annotated[AsyncSession, Depends(get_db)]
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024


class IdentityKnowledgeAccess:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], token: str,
                 application_session: AsyncSession | None = None, scope: KnowledgeScope = KnowledgeScope()):
        self._sessions = sessions
        self._token = token
        self._application_session = application_session
        self.scope = scope

    def for_scope(self, scope: KnowledgeScope) -> "IdentityKnowledgeAccess":
        return IdentityKnowledgeAccess(self._sessions, self._token, self._application_session, scope)

    async def require(self) -> None:
        async with self._sessions() as session:
            user = await current_user(session, self._token)
            if self.scope.project_id is None:
                if user.role != UserRole.ADMINISTRATOR:
                    raise HTTPException(status_code=403, detail="Operation not authorized")
                return
            if self._application_session is None:
                raise HTTPException(status_code=503, detail="Project knowledge unavailable")

            async def authorize(kind, item_id):
                if not await authorize_resource(session, user, kind, item_id):
                    raise HTTPException(status_code=404, detail="Agente no disponible.")

            try:
                await knowledge_policy(self._application_session).require(
                    AccessContext(user.id, UserRole(user.role)), self.scope, authorize,
                )
            except KnowledgeForbidden as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            except KnowledgeNotFound as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc


async def strict_knowledge_access(
    request: Request, token: Annotated[str, Depends(identity_bearer)],
    session: DB, project_id: UUID | None = None, agent_id: UUID | None = None,
) -> IdentityKnowledgeAccess:
    sessions = getattr(request.app.state, "identity_sessions", None)
    if not callable(sessions):
        raise HTTPException(status_code=503, detail="Identity service unavailable")
    try:
        scope = KnowledgeScope(project_id, agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    access = IdentityKnowledgeAccess(sessions, token, session, scope)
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
    project_id: UUID | None = None
    agent_id: UUID | None = None


class SourceResult(BaseModel):
    source_name: str
    project_id: UUID | None
    agent_id: UUID | None
    chunks: int
    pending: int


class AssignDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_name: str = Field(min_length=1, max_length=255)
    project_id: UUID
    agent_id: UUID | None = None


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
        if access is None:
            count = await service.ingest_document(document.source_name, document.content)
        else:
            count = await service.ingest_document(
                document.source_name, document.content, scope=access.scope, authorize=access.require,
            )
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


async def _search(service: RAGService, q: str, top_k: int, access: IdentityKnowledgeAccess | None = None) -> list[dict]:
    try:
        if access is None:
            return await service.search_similar(q, top_k)
        return await service.search_similar(q, top_k, scope=access.scope, authorize=access.require)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except EmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.delete("/{source_name:path}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(source_name: str, service: KnowledgeService) -> None:
    await _delete_source(source_name, service)


async def _delete_source(source_name: str, service: RAGService, access: IdentityKnowledgeAccess | None = None) -> None:
    if access is None:
        count = await service.delete_source(source_name)
    else:
        count = await service.delete_source(source_name, scope=access.scope, authorize=access.require)
    if not count:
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
    return await _search(service, q, top_k, access)


@identity_router.get("/sources", response_model=list[SourceResult])
async def identity_sources(service: KnowledgeService, access: KnowledgeAccess) -> list[KnowledgeSource]:
    return await service.sources(access.scope, access.require)


@identity_router.post("/reindex", response_model=IngestResult)
async def identity_reindex(
    service: KnowledgeService, access: KnowledgeAccess,
    source_name: Annotated[str, Query(min_length=1, max_length=255)],
) -> IngestResult:
    try:
        count = await service.reindex(source_name, access.scope, access.require)
    except EmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except KnowledgeNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return IngestResult(source_name=source_name, chunks_created=count)


@identity_router.post("/assign", response_model=IngestResult)
async def identity_assign(
    payload: AssignDocument, service: KnowledgeService, access: KnowledgeAccess,
) -> IngestResult:
    global_access = access.for_scope(KnowledgeScope())
    target_scope = KnowledgeScope(payload.project_id, payload.agent_id)
    target = access.for_scope(target_scope)
    try:
        count = await service.assign_source(payload.source_name, target_scope, global_access.require, target.require)
    except KnowledgeNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return IngestResult(source_name=payload.source_name, chunks_created=count)


class KnowledgePublishRequest(BaseModel):
    expected_draft_revision: int = Field(ge=1)


@router.get("/publication")
async def legacy_knowledge_publication(session: DB):
    publications = KnowledgePublicationStore(session)
    await publications.state(KnowledgeScope())
    await session.commit()
    return await publications.store.status("knowledge", scope_id(KnowledgeScope()))


@router.post("/publication/publish")
async def legacy_publish_knowledge(payload: KnowledgePublishRequest, session: DB):
    try:
        return await KnowledgePublicationStore(session).publish(KnowledgeScope(), payload.expected_draft_revision)
    except (NoPublicationDraft, PublicationConflict) as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@identity_router.get("/publication")
async def knowledge_publication(session: DB, access: KnowledgeAccess):
    await access.require()
    publications = KnowledgePublicationStore(session)
    await publications.state(access.scope)
    await session.commit()
    return await publications.store.status("knowledge", scope_id(access.scope))


@identity_router.get("/publication/versions")
async def knowledge_publication_versions(session: DB, access: KnowledgeAccess):
    await access.require()
    publications = KnowledgePublicationStore(session)
    await publications.state(access.scope)
    await session.commit()
    return await publications.store.versions("knowledge", scope_id(access.scope))


@identity_router.post("/publication/publish")
async def publish_knowledge(payload: KnowledgePublishRequest, session: DB, access: KnowledgeAccess):
    await access.require()
    try:
        return await KnowledgePublicationStore(session).publish(access.scope, payload.expected_draft_revision)
    except (NoPublicationDraft, PublicationConflict) as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@identity_router.delete("/{source_name:path}", status_code=status.HTTP_204_NO_CONTENT)
async def identity_delete_source(source_name: str, service: KnowledgeService, access: KnowledgeAccess) -> None:
    await access.require()
    await _delete_source(source_name, service, access)
