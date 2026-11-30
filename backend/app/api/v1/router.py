import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.api.v1 import agents, auth, executions, knowledge, mcp_servers, models, prompts

logger = logging.getLogger(__name__)
router = APIRouter()
router.include_router(auth.router)
router.include_router(models.router)
router.include_router(prompts.router)
router.include_router(mcp_servers.router)
router.include_router(agents.router)
router.include_router(knowledge.router)
router.include_router(executions.router)


@router.get("/health", tags=["health"])
async def health(session: Annotated[AsyncSession, Depends(get_db)]) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.exception("Database health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable"
        ) from exc
    return {"status": "ok", "database": "ok"}
