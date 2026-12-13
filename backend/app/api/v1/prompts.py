from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.application.prompts import (
    Prompt, PromptConflict, PromptInvalid, PromptNotFound, validate_publication as require_publication,
)
from app.composition import prompt_service
from app.models import PromptTemplate
from app.schemas.configuration import (
    PromptCreate, PromptRead, PromptUpdate, PromptVersionRead, PromptVersionSummary,
)
from app.services.prompt_templates import synchronize_prompt
from app.domain.publication import PublicationConflict


def validate_publication(prompt: PromptTemplate) -> None:
    try:
        require_publication({
            "is_draft": prompt.is_draft, "system_prompt": prompt.system_prompt,
            "user_prompt_template": prompt.user_prompt_template, "variables": prompt.variables,
        })
    except PromptInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

router = APIRouter(prefix="/prompts", tags=["prompts"], dependencies=[Depends(get_current_user)])
DB = Annotated[AsyncSession, Depends(get_db)]


async def locked_prompt(session: AsyncSession, item_id: UUID) -> Prompt:
    try:
        return await prompt_service(session).get(item_id, lock=True)
    except PromptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


async def prepare_prompt(
    session: AsyncSession, prompt: PromptTemplate, *, legacy: bool,
    infer_variables: bool, documentation: str | None = None,
) -> None:
    try:
        await synchronize_prompt(
            session, prompt, legacy=legacy, infer_variables=infer_variables, documentation=documentation,
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="El contenido o los metadatos del prompt no son válidos.") from exc


@router.get("", response_model=list[PromptRead])
async def list_prompts(session: DB):
    return await prompt_service(session).list()


@router.post("", response_model=PromptRead, status_code=status.HTTP_201_CREATED)
async def create_prompt(payload: PromptCreate, session: DB):
    try:
        return await prompt_service(session).create(payload.model_dump(), payload.model_fields_set)
    except PromptInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (PromptConflict, PublicationConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{item_id}", response_model=PromptRead)
async def read_prompt(item_id: UUID, session: DB):
    try:
        return await prompt_service(session).get(item_id)
    except PromptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/{item_id}", response_model=PromptRead)
@router.put("/{item_id}", response_model=PromptRead)
async def update_prompt(item_id: UUID, payload: PromptUpdate, session: DB):
    try:
        return await prompt_service(session).update(item_id, payload.model_dump(exclude_unset=True))
    except PromptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PromptInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (PromptConflict, PublicationConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_prompt(item_id: UUID, session: DB):
    try:
        await prompt_service(session).trash(item_id, datetime.now(timezone.utc))
    except PromptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PromptConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{item_id}/clone", response_model=PromptRead, status_code=status.HTTP_201_CREATED)
async def clone_prompt(item_id: UUID, session: DB):
    try:
        return await prompt_service(session).clone(item_id)
    except PromptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PromptInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PromptConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{item_id}/versions", response_model=list[PromptVersionSummary])
async def list_versions(item_id: UUID, session: DB):
    try:
        versions = await prompt_service(session).versions(item_id)
    except PromptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [PromptVersionSummary(
        version=item.version, source_version=item.source_version, created_at=item.created_at,
        is_draft=item.snapshot["is_draft"],
    ) for item in versions]


@router.get("/{item_id}/versions/{version}", response_model=PromptVersionRead)
async def read_version(item_id: UUID, version: int, session: DB):
    try:
        prompt, stored = await prompt_service(session).version(item_id, version)
    except PromptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return PromptVersionRead(
        **stored.snapshot, id=prompt.id, current_version=prompt.version, source_version=stored.source_version,
        created_at=stored.created_at, updated_at=stored.updated_at,
    )
