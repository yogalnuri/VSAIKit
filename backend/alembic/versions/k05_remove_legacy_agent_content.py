"""Remove preserved legacy agent content from active rows and all versions."""

import sqlalchemy as sa
from alembic import op

from app.domain.agent_template import adapt_legacy_template, render_agent_template

revision = "k05_remove_legacy_agent_content"
down_revision = "j04_split_prompts"
branch_labels = None
depends_on = None


def clean_agent(data: dict) -> dict:
    sections = dict(data.get("agent_sections") or {})
    content = data.get("template_content") or ""
    if "legacy_instructions" not in sections and "## Contenido anterior conservado" not in content:
        return data
    sections.pop("legacy_instructions", None)
    if not sections:
        sections = adapt_legacy_template(content, data.get("role") or "", data.get("description"))
    return {
        **data,
        "agent_sections": sections,
        "template_content": render_agent_template(
            data["name"], data.get("description"), "", data.get("tools") or [], sections,
        ),
    }


def upgrade() -> None:
    connection = op.get_bind()
    metadata = sa.MetaData()
    agents = sa.Table("agent_configs", metadata, autoload_with=connection)
    versions = sa.Table("agent_versions", metadata, autoload_with=connection)
    states = sa.Table("publication_states", metadata, autoload_with=connection)
    snapshots = sa.Table("published_snapshots", metadata, autoload_with=connection)

    for row in connection.execute(sa.select(agents)).mappings():
        cleaned = clean_agent(dict(row))
        connection.execute(agents.update().where(agents.c.id == row["id"]).values(
            agent_sections=cleaned["agent_sections"], template_content=cleaned["template_content"],
        ))

    for table, column, predicate in (
        (versions, versions.c.snapshot, sa.true()),
        (states, states.c.draft_snapshot, states.c.kind == "agents"),
        (snapshots, snapshots.c.snapshot, snapshots.c.kind == "agents"),
    ):
        for row_id, snapshot in connection.execute(
            sa.select(table.c.id, column).where(predicate, column.is_not(None))
        ):
            if snapshot is None:
                continue
            cleaned = clean_agent(snapshot)
            if cleaned != snapshot:
                connection.execute(table.update().where(table.c.id == row_id).values({column.name: cleaned}))

    op.create_check_constraint(
        "ck_agent_sections_no_legacy_instructions", "agent_configs",
        "NOT (agent_sections ? 'legacy_instructions')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_agent_sections_no_legacy_instructions", "agent_configs", type_="check")
