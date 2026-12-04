import os
import uuid

import bcrypt
import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.db.base import Base
from app.db.seed import DEMO_EMAIL, DEMO_PASSWORD, run_seed
from app.models import AgentConfig, LLMModelConfig, MCPServerConfig, PromptTemplate, User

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
    user = (await session.execute(select(User).where(User.email == DEMO_EMAIL))).scalar_one()
    assert user.full_name == "Usuario Demo TFM"
    assert user.hashed_password is not None
    assert bcrypt.checkpw(DEMO_PASSWORD.encode(), user.hashed_password.encode())

    models = (await session.execute(select(LLMModelConfig))).scalars().all()
    assert {(m.provider, m.model_identifier, m.temperature, m.is_default) for m in models} == {
        ("groq", "groq/llama-3.3-70b-versatile", 0.1, True),
        ("gemini", "gemini/gemini-2.5-flash", 0.2, False),
        ("ollama", "ollama/qwen2.5-coder:7b", 0.1, False),
    }
    prompts = (await session.execute(select(PromptTemplate))).scalars().all()
    assert {p.slug for p in prompts} == {
        "router-triage", "knowledge-summarizer", "architect-estimator", "developer-coder"
    }
    assert all(p.version == 1 and p.is_active for p in prompts)

    server = (await session.execute(select(MCPServerConfig))).scalar_one()
    assert (server.transport_type, server.command_or_url, server.args_json, server.is_active) == (
        "stdio", "npx", ["-y", "@modelcontextprotocol/server-filesystem", "/workspace"], True
    )
    groq = next(model for model in models if model.provider == "groq")
    prompt_slugs = {p.id: p.slug for p in prompts}
    agents = (await session.execute(select(AgentConfig))).scalars().all()
    assert {
        (a.role, prompt_slugs[a.prompt_id], a.requires_approval, a.llm_model_id) for a in agents
    } == {
        ("router", "router-triage", False, groq.id),
        ("knowledge", "knowledge-summarizer", False, groq.id),
        ("architect", "architect-estimator", True, groq.id),
        ("developer", "developer-coder", True, groq.id),
    }
    assert all(a.allowed_mcp_ids == [] for a in agents)


@pytest.mark.asyncio
async def test_seed_is_idempotent_and_preserves_edits_and_deletions(
    session: AsyncSession,
):
    await run_seed(session)
    user = (await session.execute(select(User))).scalar_one()
    original_hash = user.hashed_password
    user.full_name = "Edited name"
    prompt = (await session.execute(
        select(PromptTemplate).where(PromptTemplate.slug == "router-triage")
    )).scalar_one()
    prompt.system_prompt = "Edited prompt"
    agent = (await session.execute(
        select(AgentConfig).where(AgentConfig.role == "developer")
    )).scalar_one()
    await session.delete(agent)
    await session.flush()

    await run_seed(session)
    await run_seed(session)

    assert user.full_name == "Edited name"
    assert user.hashed_password == original_hash
    assert prompt.system_prompt == "Edited prompt"
    for model, count in (
        (User, 1), (LLMModelConfig, 3), (PromptTemplate, 4), (MCPServerConfig, 1), (AgentConfig, 3)
    ):
        assert await session.scalar(select(func.count()).select_from(model)) == count
