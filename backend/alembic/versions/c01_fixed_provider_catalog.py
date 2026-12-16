"""Replace the editable provider list with a fixed catalog of AI providers.

Models are no longer stored in the backend: they are chosen in the VS Code extension
from the selected provider, so the catalog only describes providers and how they are reached.
"""

from alembic import op
import sqlalchemy as sa

revision = "c01_fixed_provider_catalog"
down_revision = "b02_agent_project_models"
branch_labels = None
depends_on = None

# (kind, display_name, base_url, is_local, auth_type)
FIXED_PROVIDERS = [
    ("openai", "OpenAI", "https://api.openai.com/v1", False, "api_key"),
    ("microsoft_copilot", "Microsoft Copilot", None, False, "vscode_account"),
    ("github_copilot", "GitHub Copilot", None, False, "vscode_account"),
    ("google_ai_studio", "Google AI Studio", "https://generativelanguage.googleapis.com", False, "api_key"),
    ("anthropic", "Anthropic", "https://api.anthropic.com", False, "api_key"),
    ("amazon_bedrock", "Amazon Bedrock", "https://bedrock-runtime.{region}.amazonaws.com", False, "aws_bedrock_key"),
    ("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", False, "api_key"),
    ("together", "Together", "https://api.together.xyz/v1", False, "api_key"),
    ("ollama", "Ollama", "http://localhost:11434", True, "none"),
    ("lm_studio", "LM Studio", "http://localhost:1234/v1", True, "none"),
]


def upgrade() -> None:
    op.add_column("llm_providers", sa.Column("is_local", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("llm_providers", sa.Column("auth_type", sa.String(length=30), server_default="api_key", nullable=False))

    kinds = [row[0] for row in FIXED_PROVIDERS]
    op.execute(sa.text("DELETE FROM project_llm_providers WHERE provider_kind NOT IN :kinds").bindparams(
        sa.bindparam("kinds", value=tuple(kinds), expanding=True)
    ))
    op.execute(sa.text("DELETE FROM llm_providers WHERE kind NOT IN :kinds").bindparams(
        sa.bindparam("kinds", value=tuple(kinds), expanding=True)
    ))

    conn = op.get_bind()
    for kind, display_name, base_url, is_local, auth_type in FIXED_PROVIDERS:
        conn.execute(
            sa.text(
                """
                INSERT INTO llm_providers (id, kind, display_name, base_url, enabled, notes, is_local, auth_type,
                                           created_at, updated_at)
                VALUES (gen_random_uuid(), :kind, :display_name, :base_url, true, '', :is_local, :auth_type,
                        now(), now())
                ON CONFLICT (kind) DO UPDATE SET display_name = EXCLUDED.display_name,
                    base_url = EXCLUDED.base_url, is_local = EXCLUDED.is_local, auth_type = EXCLUDED.auth_type
                """
            ),
            {"kind": kind, "display_name": display_name, "base_url": base_url,
             "is_local": is_local, "auth_type": auth_type},
        )


def downgrade() -> None:
    op.drop_column("llm_providers", "auth_type")
    op.drop_column("llm_providers", "is_local")
