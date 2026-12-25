from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.api.v1.common import commit, get_or_404
from app.domain.authorization import UserRole
from app.domain.projects import can_manage_projects
from app.identity.api import CurrentUser, IdentityRoute
from app.identity.models import IdentityUser
from app.infrastructure.llm_provider_repository import list_llm_providers_ordered
from app.infrastructure.openrouter_catalog import OpenRouterCatalogError, fetch_models_for_provider
from app.models import LLMProvider
from app.schemas.llm_provider import LLMProviderModelRead, LLMProviderRead, LLMProviderUpdate

router = APIRouter(prefix="/llm-providers", tags=["llm-providers"], route_class=IdentityRoute)
DB = Annotated[AsyncSession, Depends(get_db)]


def require_catalog_manager(actor: IdentityUser) -> None:
    if not can_manage_projects(UserRole(actor.role)):
        raise HTTPException(status_code=403, detail="Solo administradores y gestores pueden gestionar proveedores.")


@router.get("", response_model=list[LLMProviderRead])
async def list_llm_providers(session: DB, actor: CurrentUser):
    rows = await list_llm_providers_ordered(session)
    return [LLMProviderRead.model_validate(row) for row in rows]


@router.get("/{item_id}/models", response_model=list[LLMProviderModelRead])
async def list_llm_provider_models(item_id: UUID, session: DB, actor: CurrentUser):
    provider = await get_or_404(session, LLMProvider, item_id)
    try:
        models = await fetch_models_for_provider(provider.kind)
    except OpenRouterCatalogError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return [] if models is None else [LLMProviderModelRead(**model) for model in models]


@router.patch("/{item_id}", response_model=LLMProviderRead)
async def update_llm_provider(item_id: UUID, payload: LLMProviderUpdate, session: DB, actor: CurrentUser):
    require_catalog_manager(actor)
    provider = await get_or_404(session, LLMProvider, item_id)
    provider.enabled = payload.enabled
    await commit(session)
    return LLMProviderRead.model_validate(provider)
