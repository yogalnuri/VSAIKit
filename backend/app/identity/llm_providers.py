from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.api.v1.common import commit, get_or_404
from app.domain.authorization import UserRole
from app.domain.projects import can_manage_projects
from app.identity.api import CurrentUser, IdentityRoute
from app.identity.models import IdentityUser
from app.models import LLMProvider
from app.schemas.llm_provider import LLMProviderRead, LLMProviderUpdate

router = APIRouter(prefix="/llm-providers", tags=["llm-providers"], route_class=IdentityRoute)
DB = Annotated[AsyncSession, Depends(get_db)]


def require_catalog_manager(actor: IdentityUser) -> None:
    if not can_manage_projects(UserRole(actor.role)):
        raise HTTPException(status_code=403, detail="Solo administradores y gestores pueden gestionar proveedores.")


@router.get("", response_model=list[LLMProviderRead])
async def list_llm_providers(session: DB, actor: CurrentUser):
    rows = await session.scalars(select(LLMProvider).order_by(LLMProvider.kind))
    return [LLMProviderRead.model_validate(row) for row in rows.all()]


@router.patch("/{item_id}", response_model=LLMProviderRead)
async def update_llm_provider(item_id: UUID, payload: LLMProviderUpdate, session: DB, actor: CurrentUser):
    require_catalog_manager(actor)
    provider = await get_or_404(session, LLMProvider, item_id)
    provider.enabled = payload.enabled
    await commit(session)
    return LLMProviderRead.model_validate(provider)
