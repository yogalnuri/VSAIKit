"""Create immutable configuration snapshots for agent versions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "i63_agent_versions"
down_revision = "h52_agent_template_sections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_configs", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.create_table(
        "agent_versions",
        sa.Column("id", postgresql.UUID(), nullable=False),
        sa.Column("agent_id", postgresql.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=True),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["agent_id"], ["agent_configs.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("agent_id", "version", name="uq_agent_version"),
        sa.CheckConstraint("version >= 1", name="ck_agent_version_positive"),
        sa.CheckConstraint(
            "source_version IS NULL OR (source_version >= 1 AND source_version < version)",
            name="ck_agent_version_source",
        ),
    )
    op.execute("""
        INSERT INTO agent_versions (id, agent_id, version, snapshot, created_at, updated_at)
        SELECT id, id, version,
               to_jsonb(agent_configs) - ARRAY['id', 'version', 'deleted_at', 'created_at', 'updated_at'],
               created_at, updated_at
        FROM agent_configs
    """)


def downgrade() -> None:
    op.drop_table("agent_versions")
    op.drop_column("agent_configs", "version")
