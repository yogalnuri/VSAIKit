"""Disable all AI providers by default; they are enabled as the extension configuration is set up."""

from alembic import op

revision = "h02_disable_llm_providers"
down_revision = "g01_additional_ai_providers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE llm_providers SET enabled = false")


def downgrade() -> None:
    # Previously enabled providers cannot be known; keep the current state.
    pass
