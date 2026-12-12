"""Add where a project's agents run: on the client (default) or on the backend."""

import sqlalchemy as sa
from alembic import op

revision = "t90_project_execution_target"
down_revision = "t89_agent_routing_instructions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("execution_target", sa.String(length=20), nullable=False, server_default="client"),
    )


def downgrade() -> None:
    op.drop_column("projects", "execution_target")
