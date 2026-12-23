from asyncio import to_thread
from contextlib import asynccontextmanager
import logging
from pathlib import Path
from typing import Annotated, AsyncIterator

from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from app.api.v1.router import health, router as api_router
from app.api.v1 import executions, knowledge
from app.api.v1.executions import shutdown_workers
from app.core.config import settings
from app.db.init_db import enable_pgvector
from app.db.seed import run_seed
from app.db.session import AsyncSessionLocal, engine, get_db
from app.identity.api import router as identity_router
from app.identity.sso_api import router as identity_sso_router
from app.identity.configuration import router as identity_configuration_router
from app.identity.cutover import require_matching_cutover
from app.identity.prompt_split import copy_split_prompt_grants
from app.identity.resource_lookup import resource_lookup
from app.identity.session import create_identity_engine
from app.identity.skills import router as identity_skills_router
from app.identity.projects import router as identity_projects_router
from app.identity.rags import router as identity_rags_router
from app.identity.llm_providers import router as identity_llm_providers_router
from app.identity.publications import router as identity_publications_router
from app.services.langfuse_observability import initialize_langfuse, shutdown_langfuse
from app.services.smtp_invitations import SmtpInvitationDelivery
from app.identity.trash import router as trash_router
from app.services.resource_lifecycle import purge_expired
import asyncio

MIGRATION_LOCK_ID = 7821301003
logger = logging.getLogger(__name__)


async def clean_trash() -> None:
    while True:
        try:
            async with AsyncSessionLocal.begin() as session:
                await purge_expired(session)
        except SQLAlchemyError:
            logger.exception("Trash cleanup failed")
        await asyncio.sleep(3600)


def upgrade_schema(connection: Connection) -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["connection"] = connection
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")


async def require_legacy_database(connection: AsyncConnection) -> None:
    if await connection.scalar(text("SELECT to_regclass('identity_cutover_state')")):
        raise RuntimeError("Identity migration detected; legacy authentication cannot start")


async def identity_health(
    request: Request, session: Annotated[AsyncSession, Depends(get_db)]
) -> dict[str, str]:
    result = await health(session)
    try:
        async with request.app.state.identity_sessions() as identity:
            await identity.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.exception("Identity database health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Identity database unavailable"
        ) from exc
    return {**result, "identity_database": "ok"}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    identity_engine = None
    cleanup = None
    try:
        initialize_langfuse()
        if settings.IDENTITY_ENABLED:
            identity_engine = create_identity_engine()
            identity_sessions = async_sessionmaker(identity_engine, expire_on_commit=False)
            async with AsyncSessionLocal() as source, identity_sessions() as identity:
                await require_matching_cutover(source, identity)
            app.state.identity_sessions = identity_sessions
            app.state.resource_exists = resource_lookup(AsyncSessionLocal)
            app.state.allow_initial_administrator = settings.IDENTITY_ALLOW_INITIAL_ADMINISTRATOR
            app.state.invitation_delivery = SmtpInvitationDelivery(settings)
        async with engine.begin() as connection:
            if not settings.IDENTITY_ENABLED:
                await require_legacy_database(connection)
            await connection.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK_ID}
            )
            await connection.run_sync(upgrade_schema)
            if settings.IDENTITY_ENABLED:
                await copy_split_prompt_grants(connection, identity_sessions)
        async with AsyncSessionLocal() as session, session.begin():
            await enable_pgvector(session)
            if not settings.IDENTITY_ENABLED:
                await run_seed(session)
        cleanup = asyncio.create_task(clean_trash())
        yield
    finally:
        if cleanup is not None:
            cleanup.cancel()
            await asyncio.gather(cleanup, return_exceptions=True)
        await shutdown_workers()
        await to_thread(shutdown_langfuse)
        if identity_engine is not None:
            await identity_engine.dispose()
        await engine.dispose()


app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_origin_regex=r"^vscode-webview://[a-zA-Z0-9][a-zA-Z0-9.-]*$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
if settings.IDENTITY_ENABLED:
    app.include_router(trash_router, prefix=settings.API_V1_STR)
    app.include_router(identity_router, prefix=settings.API_V1_STR)
    app.include_router(identity_sso_router, prefix=settings.API_V1_STR)
    app.include_router(identity_configuration_router, prefix=settings.API_V1_STR)
    app.include_router(identity_skills_router, prefix=settings.API_V1_STR)
    app.include_router(identity_projects_router, prefix=settings.API_V1_STR)
    app.include_router(identity_rags_router, prefix=settings.API_V1_STR)
    app.include_router(identity_llm_providers_router, prefix=settings.API_V1_STR)
    app.include_router(identity_publications_router, prefix=settings.API_V1_STR)
    app.include_router(executions.identity_router, prefix=settings.API_V1_STR)
    app.include_router(knowledge.identity_router, prefix=settings.API_V1_STR)
    app.add_api_route(f"{settings.API_V1_STR}/health", identity_health, methods=["GET"], tags=["health"])
else:
    app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok"}
