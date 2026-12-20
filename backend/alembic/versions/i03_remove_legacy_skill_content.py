"""Move reusable legacy skill instructions into structured fields and remove old copies."""

import sqlalchemy as sa
from alembic import op

from app.domain.skill_template import FIELD_NAMES, adapt_skill_document, render_skill_document

revision = "i03_remove_legacy_skill_content"
down_revision = "h02_disable_llm_providers"
branch_labels = None
depends_on = None

_LEGACY_KEYS = ("legacy_instructions", "legacy_metadata", "legacy_description")
_LEGACY_HEADINGS = (
    "## Contenido anterior conservado",
    "## Metadatos anteriores conservados",
    "## Descripción anterior conservada",
)


def clean_skill(data: dict) -> dict:
    sections = data.get("skill_sections") or {}
    files = data.get("files") or {}
    entrypoint = data.get("entrypoint")
    document = data.get("template_content") or files.get(entrypoint, "")
    if not any(key in sections for key in _LEGACY_KEYS) and not any(
        heading in document or heading in files.get(entrypoint, "") for heading in _LEGACY_HEADINGS
    ):
        return data

    updated = {key: value for key, value in sections.items() if key not in _LEGACY_KEYS}
    for key in FIELD_NAMES:
        updated.setdefault(key, "")
    legacy = sections.get("legacy_instructions", "")
    if legacy:
        _, converted = adapt_skill_document(legacy)
        for key in FIELD_NAMES:
            if not updated[key]:
                updated[key] = converted[key]
    elif any(heading in document for heading in _LEGACY_HEADINGS):
        _, converted = adapt_skill_document(document)
        for key in FIELD_NAMES:
            if not updated[key]:
                updated[key] = converted[key]

    document = render_skill_document(
        data["name"], data.get("description"), data.get("title") or data["name"],
        data.get("license") or "", data.get("compatibility") or "",
        "", data.get("tools") or [], updated,
    )
    return {
        **data, "skill_sections": updated, "template_content": document,
        "files": {**files, entrypoint: document},
    }


def upgrade() -> None:
    connection = op.get_bind()
    metadata = sa.MetaData()
    skills = sa.Table("skill_packages", metadata, autoload_with=connection)
    states = sa.Table("publication_states", metadata, autoload_with=connection)
    snapshots = sa.Table("published_snapshots", metadata, autoload_with=connection)

    for row in connection.execute(sa.select(skills)).mappings():
        cleaned = clean_skill(dict(row))
        connection.execute(skills.update().where(skills.c.id == row["id"]).values(
            skill_sections=cleaned["skill_sections"], files=cleaned["files"],
            template_content=cleaned["template_content"],
        ))

    for table, column in ((states, states.c.draft_snapshot), (snapshots, snapshots.c.snapshot)):
        rows = connection.execute(sa.select(table.c.id, column).where(
            table.c.kind == "skills", column.is_not(None),
        )).all()
        for row_id, snapshot in rows:
            cleaned = clean_skill(snapshot)
            if cleaned != snapshot:
                connection.execute(table.update().where(table.c.id == row_id).values({column.name: cleaned}))


def downgrade() -> None:
    # Removed legacy fields and metadata cannot be reconstructed.
    pass
