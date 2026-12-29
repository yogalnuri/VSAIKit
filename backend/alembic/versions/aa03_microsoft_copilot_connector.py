"""Enable Microsoft Copilot, which the extension reaches through the Copilot SDK (microsoft/copilot-sdk)."""

from alembic import op
import sqlalchemy as sa

revision = "aa03_microsoft_copilot_connector"
down_revision = "aa02_bedrock_foundry_connectors"
branch_labels = None
depends_on = None

CONNECTED_KINDS = ["microsoft_copilot"]


def upgrade() -> None:
    op.execute(
        sa.text("UPDATE llm_providers SET enabled = true, updated_at = now() WHERE kind IN :kinds").bindparams(
            sa.bindparam("kinds", value=tuple(CONNECTED_KINDS), expanding=True)
        )
    )


def downgrade() -> None:
    # Rows are kept because projects may reference them; only the activation is reverted.
    op.execute(
        sa.text("UPDATE llm_providers SET enabled = false, updated_at = now() WHERE kind IN :kinds").bindparams(
            sa.bindparam("kinds", value=tuple(CONNECTED_KINDS), expanding=True)
        )
    )
