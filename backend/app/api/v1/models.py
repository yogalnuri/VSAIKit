from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_execution_access
from app.api.v1.common import commit
from app.application.models import ModelConflict, ModelInput, ModelNotFound, ModelReadOnly
from app.composition import model_service
from app.domain.errors import LLMGatewayError
from app.domain.model_catalog import ModelCatalogError, ModelSource
from app.infrastructure.model_catalogs import HttpModelCatalogReader
from app.core.config import settings
from app.schemas.configuration import (
    LLMModelCreate, LLMModelPage, LLMModelRead, LLMModelUpdate, ModelCatalogStatus, ModelCatalogSync,
)
from app.services.llm_gateway import LLMGateway
from app.services.model_catalogs import record_catalog_error, sync_catalog
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/models", tags=["models"], dependencies=[Depends(get_current_user)])
DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[LLMModelRead])
async def list_models(session: DB):
    return await model_service(session).list()


async def model_page(
    session: AsyncSession, page: int, page_size: int, visible_ids: list[UUID] | None = None,
    source: ModelSource | None = None, q: str = "",
) -> LLMModelPage:
    result = await model_service(session).page(page, page_size, visible_ids, source, q)
    return LLMModelPage(items=result.items, total=result.total, page=page, page_size=page_size, source=source, query=q)


@router.get("/page", response_model=LLMModelPage)
async def paged_models(
    session: DB, page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    source: ModelSource | None = None,
    q: Annotated[str, Query(max_length=200)] = "",
):
    return await model_page(session, page, page_size, source=source, q=q)


@router.get("/catalogs", response_model=list[ModelCatalogStatus])
async def catalog_status(session: DB):
    return await model_service(session).catalogs()


@router.post("/sync")
async def synchronize_catalog(payload: ModelCatalogSync, session: DB):
    try:
        count = await sync_catalog(session, payload.source, HttpModelCatalogReader(settings))
    except ModelCatalogError as exc:
        logger.warning("Model catalog %s synchronization failed: %s", payload.source, exc)
        await session.rollback()
        await record_catalog_error(session, payload.source, str(exc))
        await commit(session)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    await commit(session)
    return {"source": payload.source, "models": count}


@router.post("", response_model=LLMModelRead, status_code=status.HTTP_201_CREATED)
async def create_model(payload: LLMModelCreate, session: DB):
    try:
        return await model_service(session).create(ModelInput(**payload.model_dump()))
    except ModelConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{item_id}", response_model=LLMModelRead)
async def read_model(item_id: UUID, session: DB):
    try:
        return await model_service(session).get(item_id)
    except ModelNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/{item_id}", response_model=LLMModelRead)
@router.put("/{item_id}", response_model=LLMModelRead)
async def update_model(item_id: UUID, payload: LLMModelUpdate, session: DB):
    try:
        return await model_service(session).update(item_id, payload.model_dump(exclude_unset=True))
    except ModelNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ModelReadOnly as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_model(item_id: UUID, session: DB):
    try:
        await model_service(session).delete(item_id)
    except ModelNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ModelConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{item_id}/test", dependencies=[Depends(require_execution_access)])
async def test_model(item_id: UUID, session: DB):
    try:
        return await model_service(session).test(item_id, LLMGateway())
    except ModelNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMGatewayError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
