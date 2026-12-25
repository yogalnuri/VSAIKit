import os
import uuid

import bcrypt
import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.base import Base
from app.db.seed import run_seed
from app.models import MCPServerConfig, PromptTemplate

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is required for database tests"
)


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                schema = f"seed_test_{uuid.uuid4().hex}"
                await connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
                await connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}", public')
                await connection.run_sync(lambda sync_connection: Base.metadata.create_all(
                    sync_connection, checkfirst=False
                ))
                async with AsyncSession(bind=connection) as db_session:
                    yield db_session
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_seed_values_and_agent_links(session: AsyncSession):
    await run_seed(session)

    prompts = (await session.execute(select(PromptTemplate))).scalars().all()
    assert {p.slug for p in prompts} == {
        "router-triage", "router-triage-system",
        "architect-estimator", "architect-estimator-system",
        "developer-coder", "developer-coder-system",
    }
    assert all(p.version == 1 and p.is_active for p in prompts)

    server = (await session.execute(select(MCPServerConfig))).scalar_one()
    assert (server.transport_type, server.command_or_url, server.args_json, server.is_active) == (
        "stdio", "npx", ["-y", "@modelcontextprotocol/server-filesystem", "/workspace"], True
    )


@pytest.mark.asyncio
async def test_seed_is_idempotent_and_preserves_edits_and_deletions(
    session: AsyncSession,
):
    await run_seed(session)
    prompt = (await session.execute(
        select(PromptTemplate).where(PromptTemplate.slug == "router-triage")
    )).scalar_one()
    prompt.system_prompt = "Edited prompt"
    await session.flush()

    await run_seed(session)
    await run_seed(session)

    assert prompt.system_prompt == "Edited prompt"
    for model, count in ((PromptTemplate, 6), (MCPServerConfig, 1)):
        assert await session.scalar(select(func.count()).select_from(model)) == count
