"""Store the uploaded Markdown template's original filename."""

import sqlalchemy as sa
from alembic import op

revision = "w03_response_template_name"
down_revision = "v02_agent_response_templates"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column(
        "agent_configs",
        sa.Column("response_template_name", sa.String(length=255), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("agent_configs", "response_template_name")
