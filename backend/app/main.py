from asyncio import to_thread
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.api.v1.router import router as api_router
from app.api.v1.executions import shutdown_workers
from app.core.config import settings
from app.db.init_db import enable_pgvector
from app.db.seed import run_seed
from app.db.session import AsyncSessionLocal, engine
from app.services.langfuse_observability import initialize_langfuse, shutdown_langfuse

MIGRATION_LOCK_ID = 7821301003


def upgrade_schema(connection: Connection) -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["connection"] = connection
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        initialize_langfuse()
        async with engine.begin() as connection:
            await connection.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK_ID}
            )
            await connection.run_sync(upgrade_schema)
        async with AsyncSessionLocal() as session:
            async with session.begin():
                await enable_pgvector(session)
                await run_seed(session)
        yield
    finally:
        await shutdown_workers()
        await to_thread(shutdown_langfuse)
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
app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok"}
