"""Remove model preferences from prompts and skills, preserving their identities."""

import re

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "l96_agent_only_models"
down_revision = "k85_skill_template_sections"
branch_labels = None
depends_on = None


def without_model(content: str) -> str:
    header = re.match(r"^---\r?\n(.*?)\r?\n---(?:\r?\n|$)", content, re.DOTALL)
    if header is None:
        return content
    return re.sub(r"(?m)^model[ \t]*:[^\r\n]*\r?\n", "", header[0]) + content[header.end():]


def upgrade() -> None:
    connection = op.get_bind()
    for table_name, constraint in (
        ("prompt_templates", "fk_prompt_preferred_model"),
        ("skill_packages", "fk_skill_preferred_model"),
    ):
        op.drop_constraint(constraint, table_name, type_="foreignkey")
        op.drop_column(table_name, "llm_model_id")
    prompts = sa.table(
        "prompt_templates", sa.column("id", postgresql.UUID()), sa.column("template_content", sa.Text()),
    )
    for item in connection.execute(sa.select(prompts)).mappings():
        connection.execute(prompts.update().where(prompts.c.id == item["id"]).values(
            template_content=without_model(item["template_content"]),
        ))
    versions = sa.table(
        "prompt_versions", sa.column("id", postgresql.UUID()), sa.column("snapshot", postgresql.JSONB()),
    )
    for item in connection.execute(sa.select(versions)).mappings():
        snapshot = {key: value for key, value in item["snapshot"].items() if key != "llm_model_id"}
        snapshot["template_content"] = without_model(snapshot["template_content"])
        connection.execute(versions.update().where(versions.c.id == item["id"]).values(snapshot=snapshot))
    skills = sa.table(
        "skill_packages", sa.column("id", postgresql.UUID()), sa.column("entrypoint", sa.String()),
        sa.column("files", postgresql.JSONB()), sa.column("template_content", sa.Text()),
    )
    for item in connection.execute(sa.select(skills)).mappings():
        document = without_model(item["files"][item["entrypoint"]])
        connection.execute(skills.update().where(skills.c.id == item["id"]).values(
            template_content=document, files={**item["files"], item["entrypoint"]: document},
        ))


def downgrade() -> None:
    for table_name, constraint in (
        ("prompt_templates", "fk_prompt_preferred_model"),
        ("skill_packages", "fk_skill_preferred_model"),
    ):
        op.add_column(table_name, sa.Column("llm_model_id", postgresql.UUID(), nullable=True))
        op.create_foreign_key(
            constraint, table_name, "llm_model_configs", ["llm_model_id"], ["id"], ondelete="RESTRICT",
        )
