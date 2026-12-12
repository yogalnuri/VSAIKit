"""Store optional agent response templates and project output directories."""

import sqlalchemy as sa
from alembic import op

revision = "v02_agent_response_templates"
down_revision = "u01_project_workflows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_configs",
        sa.Column("response_template", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "projects",
        sa.Column("response_output_dir", sa.String(length=260), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("projects", "response_output_dir")
    op.drop_column("agent_configs", "response_template")
