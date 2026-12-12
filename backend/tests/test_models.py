import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.domain.skill_package import SkillFormat
from app.models import (
    AgentConfig,
    ExecutionRun,
    KnowledgeChunk,
    LLMModelConfig,
    MCPServerConfig,
    PromptTemplate,
    SkillPackage,
    User,
)
from app.schemas.configuration import SkillCreate
from app.services.skill_packages import create_skill, skill_file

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
                async with AsyncSession(bind=connection) as db_session:
                    yield db_session
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_defaults_and_json_values_are_independent(session: AsyncSession):
    user = User(email=f"{uuid.uuid4()}@example.test", hashed_password="hash")
    first = MCPServerConfig(name=str(uuid.uuid4()), transport_type="stdio", command_or_url="a")
    second = MCPServerConfig(name=str(uuid.uuid4()), transport_type="sse", command_or_url="b")
    session.add_all([user, first, second])
    await session.flush()
    run = ExecutionRun(user_id=user.id, input_ticket="ticket")
    session.add(run)
    await session.flush()

    assert isinstance(user.id, uuid.UUID)
    assert user.is_active is True
    assert (run.status, run.workflow_type, run.total_tokens, run.estimated_cost_usd) == (
        "running",
        "auto",
        0,
        0.0,
    )
    assert run.trace_json == []
    first.args_json.append("one")
    assert second.args_json == []
    assert first.env_vars_json == second.env_vars_json == {}
    assert await session.scalar(select(ExecutionRun).where(ExecutionRun.id == run.id)) is run


@pytest.mark.asyncio
async def test_agent_restricts_deletion_of_referenced_model_and_prompt(session: AsyncSession):
    model = LLMModelConfig(name=str(uuid.uuid4()), provider="test", model_identifier="test/model")
    prompt = PromptTemplate(slug="test", system_prompt="system", user_prompt_template="user")
    session.add_all([model, prompt])
    await session.flush()
    session.add(
        AgentConfig(
            name=str(uuid.uuid4()),
            role="router",
            llm_model_id=model.id,
            prompt_id=prompt.id,
        )
    )
    await session.flush()

    for parent in (model, prompt):
        with pytest.raises(IntegrityError):
            async with session.begin_nested():
                await session.delete(parent)
                await session.flush()


@pytest.mark.asyncio
async def test_knowledge_embedding_dimension(session: AsyncSession):
    valid = KnowledgeChunk(source_name="test", content="content", embedding=[0.0] * 384)
    session.add(valid)
    await session.flush()
    assert valid.metadata_json == {}

    with pytest.raises(StatementError):
        async with session.begin_nested():
            session.add(KnowledgeChunk(source_name="test", content="content", embedding=[0.0]))
            await session.flush()


@pytest.mark.asyncio
async def test_migrated_skill_table_persists_package(session: AsyncSession):
    skill = create_skill(SkillCreate(
        name=str(uuid.uuid4()), format=SkillFormat.GENERIC_INSTRUCTIONS,
        entrypoint="guide.md", files={"guide.md": "Instructions"},
    ))
    session.add(skill)
    await session.flush()
    skill_id = skill.id
    session.expunge(skill)
    stored = await session.get(SkillPackage, skill_id)
    assert stored is not None
    assert skill_file(stored).rstrip().endswith("Instructions")
