import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.health import DatabaseUnavailable, check_database
from app.api.deps import get_db
from app.api.v1 import agents, auth, executions, knowledge, mcp_servers, models, prompts, publications
from app.composition import database_probe

logger = logging.getLogger(__name__)
router = APIRouter()
router.include_router(auth.router)
router.include_router(models.router)
router.include_router(prompts.router)
router.include_router(mcp_servers.router)
router.include_router(agents.router)
router.include_router(knowledge.router)
router.include_router(executions.router)
router.include_router(publications.router)


@router.get("/health", tags=["health"])
async def health(session: Annotated[AsyncSession, Depends(get_db)]) -> dict[str, str]:
    try:
        return await check_database(database_probe(session))
    except DatabaseUnavailable as exc:
        logger.exception("Database health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable"
        ) from exc
