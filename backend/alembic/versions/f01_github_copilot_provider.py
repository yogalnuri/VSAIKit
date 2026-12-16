"""Add GitHub Copilot as a fixed AI provider, authenticated through the VS Code account."""

from alembic import op
import sqlalchemy as sa

revision = "f01_github_copilot_provider"
down_revision = "e01_drop_legacy_model_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            INSERT INTO llm_providers (id, kind, display_name, base_url, enabled, notes, is_local, auth_type,
                                       created_at, updated_at)
            VALUES (gen_random_uuid(), 'github_copilot', 'GitHub Copilot', NULL, true, '', false,
                    'vscode_account', now(), now())
            ON CONFLICT (kind) DO UPDATE SET display_name = EXCLUDED.display_name,
                is_local = EXCLUDED.is_local, auth_type = EXCLUDED.auth_type
            """
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM project_llm_providers WHERE provider_kind = 'github_copilot'"))
    op.execute(sa.text("DELETE FROM llm_providers WHERE kind = 'github_copilot'"))
