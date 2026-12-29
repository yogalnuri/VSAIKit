"""Enable the Amazon Bedrock and Microsoft Foundry connectors added to the extension."""

from alembic import op
import sqlalchemy as sa

revision = "aa02_bedrock_foundry_connectors"
down_revision = "aa01_genkit_provider_connectors"
branch_labels = None
depends_on = None

# Kinds with an SDK connector in vscode-extension/src/providers (AWS SDK and Foundry SDK).
CONNECTED_KINDS = ["amazon_bedrock", "microsoft_foundry"]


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
