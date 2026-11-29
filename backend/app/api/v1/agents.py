from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.api.v1.common import commit, get_or_404
from app.models import AgentConfig, LLMModelConfig, PromptTemplate
from app.schemas.configuration import AgentCreate, AgentRead, AgentUpdate

router = APIRouter(prefix="/agents", tags=["agents"], dependencies=[Depends(get_current_user)])
DB = Annotated[AsyncSession, Depends(get_db)]


async def validate_references(session: AsyncSession, model_id: UUID, prompt_id: UUID) -> None:
    if await session.get(LLMModelConfig, model_id) is None:
        raise HTTPException(status_code=422, detail="LLM model does not exist")
    if await session.get(PromptTemplate, prompt_id) is None:
        raise HTTPException(status_code=422, detail="Prompt does not exist")


def serialize_mcp_ids(values: dict[str, Any]) -> dict[str, Any]:
    if "allowed_mcp_ids" in values:
        values["allowed_mcp_ids"] = [str(item) for item in values["allowed_mcp_ids"]]
    return values


@router.get("", response_model=list[AgentRead])
async def list_agents(session: DB):
    return (await session.scalars(select(AgentConfig).order_by(AgentConfig.name))).all()


@router.post("", response_model=AgentRead, status_code=status.HTTP_201_CREATED)
async def create_agent(payload: AgentCreate, session: DB):
    await validate_references(session, payload.llm_model_id, payload.prompt_id)
    agent = AgentConfig(**serialize_mcp_ids(payload.model_dump()))
    session.add(agent)
    await commit(session)
    await session.refresh(agent)
    return agent


@router.get("/{item_id}", response_model=AgentRead)
async def read_agent(item_id: UUID, session: DB):
    return await get_or_404(session, AgentConfig, item_id)


@router.patch("/{item_id}", response_model=AgentRead)
@router.put("/{item_id}", response_model=AgentRead)
async def update_agent(item_id: UUID, payload: AgentUpdate, session: DB):
    agent = await get_or_404(session, AgentConfig, item_id)
    changes = serialize_mcp_ids(payload.model_dump(exclude_unset=True))
    await validate_references(
        session, changes.get("llm_model_id", agent.llm_model_id), changes.get("prompt_id", agent.prompt_id)
    )
    for key, value in changes.items():
        setattr(agent, key, value)
    await commit(session)
    await session.refresh(agent)
    return agent


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(item_id: UUID, session: DB):
    await session.delete(await get_or_404(session, AgentConfig, item_id))
    await commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
