"""Separate working drafts from immutable publications without deleting legacy history."""

from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "x04_publications"
down_revision = "w03_response_template_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("projects", "mcp_server_configs"):
        op.add_column(table, sa.Column("is_draft", sa.Boolean(), nullable=False, server_default="false"))
    for name, extra, constraint in (
        ("publication_states", [
            sa.Column("published_version", sa.Integer()),
            sa.Column("draft_version", sa.Integer()),
            sa.Column("draft_revision", sa.Integer()),
            sa.Column("draft_snapshot", JSONB()),
        ], sa.UniqueConstraint("kind", "resource_id", name="uq_publication_resource")),
        ("published_snapshots", [
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("snapshot", JSONB(), nullable=False),
        ], sa.UniqueConstraint("kind", "resource_id", "version", name="uq_published_snapshot")),
    ):
        op.create_table(name,
                        sa.Column("id", UUID(as_uuid=True), primary_key=True),
                        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
                        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
                        sa.Column("kind", sa.String(30), nullable=False),
                        sa.Column("resource_id", UUID(as_uuid=True), nullable=False), *extra, constraint)
    connection = op.get_bind()
    metadata = sa.MetaData()
    states = sa.Table("publication_states", metadata, autoload_with=connection)
    snapshots = sa.Table("published_snapshots", metadata, autoload_with=connection)
    # No se borra ni renumera el historial legacy. Los drafts históricos no son publicaciones.
    for kind, table_name, history_name, foreign_key in (
        ("agents", "agent_configs", "agent_versions", "agent_id"),
        ("prompts", "prompt_templates", "prompt_versions", "prompt_id"),
        ("skills", "skill_packages", None, None),
        ("mcp-servers", "mcp_server_configs", None, None),
    ):
        table = sa.Table(table_name, metadata, autoload_with=connection)
        rows = connection.execute(sa.select(table)).mappings().all()
        for row in rows:
            # PostgreSQL convierte UUID y fechas a JSON sin depender de modelos actuales.
            active = connection.scalar(sa.text(f"SELECT to_jsonb(t) FROM {table_name} t WHERE id=:id"),
                                       {"id": row["id"]})
            history = []
            if history_name:
                history = connection.execute(sa.text(
                    f"SELECT version,snapshot,created_at FROM {history_name} "
                    f"WHERE {foreign_key}=:id AND NOT COALESCE((snapshot->>'is_draft')::boolean,false) "
                    "ORDER BY version"
                ), {"id": row["id"]}).mappings().all()
            versions = {item["version"]: item for item in history}
            if not row["is_draft"]:
                versions[row.get("version", 1)] = {
                    "version": row.get("version", 1), "snapshot": active, "created_at": row["updated_at"],
                }
            baseline = max(versions, default=None)
            for item in versions.values():
                connection.execute(snapshots.insert().values(
                    id=uuid4(), kind=kind, resource_id=row["id"], version=item["version"],
                    published_at=item["created_at"], snapshot=item["snapshot"],
                ))
            draft = active if row["is_draft"] else None
            if draft:
                draft["version"] = (baseline or 0) + 1
            connection.execute(states.insert().values(
                id=uuid4(), kind=kind, resource_id=row["id"], published_version=baseline,
                draft_version=(baseline or 0) + 1 if draft else None,
                draft_revision=1 if draft else None, draft_snapshot=draft,
            ))
            if row["is_draft"] and baseline is not None:
                prior = versions[baseline]["snapshot"]
                values = {key: value for key, value in prior.items() if key in table.c and key not in (
                    "id", "created_at", "updated_at", "deleted_at",
                )}
                for key in values:
                    if isinstance(table.c[key].type, UUID) and values[key] is not None:
                        from uuid import UUID as PythonUUID
                        values[key] = PythonUUID(values[key])
                values.update(version=baseline, is_draft=False)
                connection.execute(table.update().where(table.c.id == row["id"]).values(**values))
    # Los proyectos se inicializan con todas sus asignaciones/flows mediante el repositorio;
    # RAG se inicializa por ámbito con todos los chunks existentes, nunca por documento.


def downgrade() -> None:
    op.drop_table("published_snapshots")
    op.drop_table("publication_states")
    for table in ("mcp_server_configs", "projects"):
        op.drop_column(table, "is_draft")
