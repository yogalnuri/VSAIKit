"""Store workflow definitions independently for each project."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "u01_project_workflows"
down_revision = "t90_project_execution_target"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_workflows",
        sa.Column("id", sa.Uuid(), nullable=False, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("definition_json", JSONB(), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
    )
    op.create_index("ix_project_workflows_project_id", "project_workflows", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_project_workflows_project_id", table_name="project_workflows")
    op.drop_table("project_workflows")
