import os
import uuid

import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.domain.skill_package import SkillFormat
from app.models.skill import SkillPackage
from app.schemas.configuration import SkillCreate, SkillUpdate
from app.services.skill_packages import create_skill, skill_file, update_skill

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="Isolated PostgreSQL database required"
)


@pytest_asyncio.fixture
async def skill_sessions():
    url = os.environ["DATABASE_URL"]
    schema = f"skill_test_{uuid.uuid4().hex}"
    admin = create_async_engine(url)
    engine = create_async_engine(
        url, connect_args={"server_settings": {"search_path": f'"{schema}",public'}}
    )
    try:
        async with admin.begin() as connection:
            await connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        async with engine.begin() as connection:
            await connection.run_sync(lambda conn: SkillPackage.__table__.create(conn))
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.dispose()


@pytest.mark.asyncio
async def test_skill_files_persist_and_only_entrypoint_is_returned(skill_sessions):
    files = {
        "SKILL.md": "# Workflow\nRead references/guide.md",
        "references/guide.md": "More detail",
        "scripts/example.py": "raise RuntimeError('must not execute')",
    }
    async with skill_sessions.begin() as session:
        skill = create_skill(SkillCreate(
            name="example", format=SkillFormat.AGENT_SKILL, entrypoint="SKILL.md", files=files,
        ))
        session.add(skill)
        await session.flush()
        skill_id = skill.id
    async with skill_sessions() as session:
        stored = await session.get(SkillPackage, skill_id)
        assert stored is not None
        assert stored.files["references/guide.md"] == files["references/guide.md"]
        assert stored.files["scripts/example.py"] == files["scripts/example.py"]
        assert "Read references/guide.md" in skill_file(stored)
        assert skill_file(stored, "scripts/example.py") == files["scripts/example.py"]
        with pytest.raises(ValueError, match="does not exist"):
            skill_file(stored, "../secrets")


@pytest.mark.asyncio
async def test_update_validates_the_whole_package_before_mutating(skill_sessions):
    async with skill_sessions.begin() as session:
        skill = create_skill(SkillCreate(
            name="example", format=SkillFormat.AGENT_SKILL,
            entrypoint="SKILL.md", files={"SKILL.md": "Original"},
        ))
        session.add(skill)
        await session.flush()
        with pytest.raises(ValidationError):
            update_skill(skill, SkillUpdate(name="Changed", files={"other.md": "Invalid"}))
        assert skill.name == "example"
        assert "other.md" not in skill.files
        assert "Original" in skill.files["SKILL.md"]
        update_skill(skill, SkillUpdate(
            format=SkillFormat.COPILOT_INSTRUCTIONS,
            entrypoint="team.instructions.md", files={"team.instructions.md": "Updated"},
        ))
        assert "Updated" in skill_file(skill)
        update_skill(skill, SkillUpdate(is_active=False))
        with pytest.raises(ValueError, match="inactive"):
            skill_file(skill)
