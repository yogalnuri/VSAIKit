from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_execution_access
from app.api.v1.common import commit, get_or_404
from app.domain.errors import LLMGatewayError
from app.models import LLMModelConfig
from app.schemas.configuration import LLMModelCreate, LLMModelRead, LLMModelUpdate
from app.services.llm_gateway import LLMGateway

router = APIRouter(prefix="/models", tags=["models"], dependencies=[Depends(get_current_user)])
DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[LLMModelRead])
async def list_models(session: DB):
    return (await session.scalars(select(LLMModelConfig).order_by(LLMModelConfig.name))).all()


@router.post("", response_model=LLMModelRead, status_code=status.HTTP_201_CREATED)
async def create_model(payload: LLMModelCreate, session: DB):
    model = LLMModelConfig(**payload.model_dump())
    session.add(model)
    await commit(session)
    await session.refresh(model)
    return model


@router.get("/{item_id}", response_model=LLMModelRead)
async def read_model(item_id: UUID, session: DB):
    return await get_or_404(session, LLMModelConfig, item_id)


@router.patch("/{item_id}", response_model=LLMModelRead)
@router.put("/{item_id}", response_model=LLMModelRead)
async def update_model(item_id: UUID, payload: LLMModelUpdate, session: DB):
    model = await get_or_404(session, LLMModelConfig, item_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(model, key, value)
    await commit(session)
    await session.refresh(model)
    return model


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_model(item_id: UUID, session: DB):
    await session.delete(await get_or_404(session, LLMModelConfig, item_id))
    await commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{item_id}/test", dependencies=[Depends(require_execution_access)])
async def test_model(item_id: UUID, session: DB):
    model = await get_or_404(session, LLMModelConfig, item_id)
    try:
        return await LLMGateway().generate(model, [{"role": "user", "content": "Responde OK"}])
    except LLMGatewayError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
