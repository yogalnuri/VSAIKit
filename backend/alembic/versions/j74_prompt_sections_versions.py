"""Structure prompt templates and preserve their existing revisions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.domain.prompt_template import adapt_prompt_sections, template_variables

revision = "j74_prompt_sections_versions"
down_revision = "i63_agent_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("prompt_templates", sa.Column("name", sa.String(100), nullable=False, server_default=""))
    op.add_column("prompt_templates", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("prompt_templates", sa.Column("llm_model_id", postgresql.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_prompt_preferred_model", "prompt_templates", "llm_model_configs",
        ["llm_model_id"], ["id"], ondelete="RESTRICT",
    )
    for column, default in (("tools", "[]"), ("variables", "[]"), ("prompt_sections", "{}")):
        op.add_column("prompt_templates", sa.Column(column, postgresql.JSONB(), nullable=False, server_default=default))
    prompts = sa.table(
        "prompt_templates", sa.column("id", postgresql.UUID()),
        sa.column("slug", sa.String()), sa.column("name", sa.String()),
        sa.column("system_prompt", sa.Text()), sa.column("user_prompt_template", sa.Text()),
        sa.column("template_content", sa.Text()), sa.column("variables", postgresql.JSONB()),
        sa.column("prompt_sections", postgresql.JSONB()),
    )
    connection = op.get_bind()
    for item in connection.execute(sa.select(prompts)).mappings():
        connection.execute(
            prompts.update().where(prompts.c.id == item["id"]).values(
                name=item["slug"], variables=template_variables(item["user_prompt_template"]),
                prompt_sections=adapt_prompt_sections(
                    item["system_prompt"], item["user_prompt_template"], item["template_content"],
                ),
            )
        )
    op.create_table(
        "prompt_versions",
        sa.Column("id", postgresql.UUID(), nullable=False),
        sa.Column("prompt_id", postgresql.UUID(), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=True),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["prompt_id"], ["prompt_templates.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("prompt_id", "version", name="uq_prompt_version"),
        sa.UniqueConstraint("slug", "version", name="uq_prompt_history_slug_version"),
        sa.CheckConstraint("version >= 1", name="ck_prompt_version_positive"),
        sa.CheckConstraint(
            "source_version IS NULL OR (source_version >= 1 AND source_version < version)",
            name="ck_prompt_version_source",
        ),
    )
    op.execute("""
        INSERT INTO prompt_versions (id, prompt_id, slug, version, snapshot, created_at, updated_at)
        SELECT id, id, slug, version,
               to_jsonb(prompt_templates) - ARRAY['id', 'deleted_at', 'created_at', 'updated_at'],
               created_at, updated_at FROM prompt_templates
    """)


def downgrade() -> None:
    op.drop_table("prompt_versions")
    op.drop_constraint("fk_prompt_preferred_model", "prompt_templates", type_="foreignkey")
    for column in ("prompt_sections", "variables", "tools", "llm_model_id", "description", "name"):
        op.drop_column("prompt_templates", column)
