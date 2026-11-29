from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.api.v1.common import commit, get_or_404
from app.models import PromptTemplate
from app.schemas.configuration import PromptCreate, PromptRead, PromptUpdate

router = APIRouter(prefix="/prompts", tags=["prompts"], dependencies=[Depends(get_current_user)])
DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[PromptRead])
async def list_prompts(session: DB):
    return (await session.scalars(
        select(PromptTemplate).order_by(PromptTemplate.slug, PromptTemplate.version)
    )).all()


@router.post("", response_model=PromptRead, status_code=status.HTTP_201_CREATED)
async def create_prompt(payload: PromptCreate, session: DB):
    prompt = PromptTemplate(**payload.model_dump())
    session.add(prompt)
    await commit(session)
    await session.refresh(prompt)
    return prompt


@router.get("/{item_id}", response_model=PromptRead)
async def read_prompt(item_id: UUID, session: DB):
    return await get_or_404(session, PromptTemplate, item_id)


@router.patch("/{item_id}", response_model=PromptRead)
@router.put("/{item_id}", response_model=PromptRead)
async def update_prompt(item_id: UUID, payload: PromptUpdate, session: DB):
    prompt = await get_or_404(session, PromptTemplate, item_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(prompt, key, value)
    await commit(session)
    await session.refresh(prompt)
    return prompt


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_prompt(item_id: UUID, session: DB):
    await session.delete(await get_or_404(session, PromptTemplate, item_id))
    await commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{item_id}/clone", response_model=PromptRead, status_code=status.HTTP_201_CREATED)
async def clone_prompt(item_id: UUID, session: DB):
    source = await get_or_404(session, PromptTemplate, item_id)
    await session.execute(
        text("SELECT pg_advisory_xact_lock(7821, hashtext(:slug))"), {"slug": source.slug}
    )
    latest = await session.scalar(
        select(func.max(PromptTemplate.version)).where(PromptTemplate.slug == source.slug)
    )
    clone = PromptTemplate(
        slug=source.slug,
        version=(latest or 0) + 1,
        system_prompt=source.system_prompt,
        user_prompt_template=source.user_prompt_template,
        output_schema_json=source.output_schema_json,
        is_active=source.is_active,
    )
    session.add(clone)
    await commit(session)
    await session.refresh(clone)
    return clone
