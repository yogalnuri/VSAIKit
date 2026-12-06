"""Structure skills without changing their identity or auxiliary files."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from uuid import UUID

from app.domain.skill_package import SkillFormat, validate_skill_package
from app.domain.skill_template import (
    FIELD_NAMES, adapt_skill_document, normalize_skill_name, render_skill_document,
)

revision = "k85_skill_template_sections"
down_revision = "j74_prompt_sections_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column, length in (("title", 200), ("license", 100)):
        op.add_column("skill_packages", sa.Column(column, sa.String(length), nullable=False, server_default=""))
    op.add_column("skill_packages", sa.Column("compatibility", sa.Text(), nullable=False, server_default=""))
    op.add_column("skill_packages", sa.Column("llm_model_id", postgresql.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_skill_preferred_model", "skill_packages", "llm_model_configs",
        ["llm_model_id"], ["id"], ondelete="RESTRICT",
    )
    for column, default in (("tools", "[]"), ("skill_sections", "{}")):
        op.add_column("skill_packages", sa.Column(column, postgresql.JSONB(), nullable=False, server_default=default))
    skills = sa.table(
        "skill_packages", sa.column("id", postgresql.UUID()), sa.column("name", sa.String()),
        sa.column("description", sa.Text()), sa.column("format", sa.String()),
        sa.column("entrypoint", sa.String()), sa.column("files", postgresql.JSONB()),
        sa.column("template_content", sa.Text()), sa.column("is_draft", sa.Boolean()),
        sa.column("title", sa.String()), sa.column("license", sa.String()),
        sa.column("compatibility", sa.Text()), sa.column("tools", postgresql.JSONB()),
        sa.column("skill_sections", postgresql.JSONB()),
    )
    connection = op.get_bind()
    rows = list(connection.execute(sa.select(skills).order_by(skills.c.id)).mappings())
    names: dict[UUID, str] = {}
    used: set[str] = set()
    reserved_temporary = {item["name"] for item in rows}
    for item in rows:
        base_name = normalize_skill_name(item["name"])
        name = base_name
        counter = 0
        while name in used:
            suffix = "-" + item["id"].hex[:10] + (f"-{counter}" if counter else "")
            name = base_name[:64 - len(suffix)].rstrip("-") + suffix
            counter += 1
        used.add(name)
        names[item["id"]] = name
        temporary = "__skill_migration_" + item["id"].hex
        while temporary in reserved_temporary:
            temporary += "_"
        reserved_temporary.add(temporary)
        connection.execute(
            skills.update().where(skills.c.id == item["id"]).values(name=temporary)
        )
    for item in rows:
        metadata, sections = adapt_skill_document(item["files"].get(item["entrypoint"], ""))
        description = item["description"] or metadata.get("description") or None
        if description and len(description) > 1024:
            sections["legacy_description"] = description
            description = description[:1024]
        title = metadata.get("title") or item["name"]
        if len(title) > 200:
            sections["legacy_instructions"] += "\nTítulo anterior: " + title
            title = title[:200]
        license = metadata.get("license", "")
        compatibility = metadata.get("compatibility", "")
        tools = metadata.get("allowed-tools", "").split()
        if len(license) > 100:
            license = ""
        if len(compatibility) > 2000:
            compatibility = ""
        if len(tools) > 64 or any(len(tool) > 100 for tool in tools):
            tools = []
        if sum(len(value) for value in sections.values()) > 200000:
            raise ValueError("Existing skill exceeds the structured content limit")
        draft = item["is_draft"] or not any(
            sections[key].strip() for key in FIELD_NAMES if key not in ("legacy_metadata", "legacy_description")
        )
        document = render_skill_document(
            names[item["id"]], description, title, license, compatibility, "", tools, sections,
        )
        files = {**item["files"], item["entrypoint"]: document}
        validate_skill_package(
            SkillFormat(item["format"]), item["entrypoint"], files, allow_empty_entrypoint=draft,
        )
        connection.execute(skills.update().where(skills.c.id == item["id"]).values(
            name=names[item["id"]], description=description, title=title, license=license,
            compatibility=compatibility, tools=tools, skill_sections=sections,
            files=files, template_content=document, is_draft=draft,
        ))
    op.alter_column("skill_packages", "name", type_=sa.String(64), existing_type=sa.String(100))


def downgrade() -> None:
    op.alter_column("skill_packages", "name", type_=sa.String(100), existing_type=sa.String(64))
    op.drop_constraint("fk_skill_preferred_model", "skill_packages", type_="foreignkey")
    for column in ("skill_sections", "tools", "llm_model_id", "compatibility", "license", "title"):
        op.drop_column("skill_packages", column)
