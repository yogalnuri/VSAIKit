"""Register the providers with Genkit connectors in the extension and enable every connected provider."""

from alembic import op
import sqlalchemy as sa

revision = "aa01_genkit_provider_connectors"
down_revision = "p02_agent_model_parameters"
branch_labels = None
depends_on = None

# (kind, display_name, base_url, auth_type) for providers missing from the catalog.
NEW_PROVIDERS = [
    ("deepseek", "DeepSeek", "https://api.deepseek.com/v1", "api_key"),
    ("mistral", "Mistral AI", "https://api.mistral.ai/v1", "api_key"),
    ("xai", "xAI (Grok)", "https://api.x.ai/v1", "api_key"),
    ("cohere", "Cohere", "https://api.cohere.ai/compatibility/v1", "api_key"),
]

# Kinds with a connector in vscode-extension/src/domain/providerCatalog.ts.
CONNECTED_KINDS = [
    "openai",
    "anthropic",
    "google_ai_studio",
    "google_vertex_ai",
    "openrouter",
    "together",
    "groq",
    "fireworks",
    "deepseek",
    "mistral",
    "xai",
    "cohere",
    "nvidia_nim",
    "huggingface",
    "vercel_ai_gateway",
    "ollama",
    "lm_studio",
    "github_copilot",
]


def upgrade() -> None:
    conn = op.get_bind()
    for kind, display_name, base_url, auth_type in NEW_PROVIDERS:
        conn.execute(
            sa.text(
                """
                INSERT INTO llm_providers (id, kind, display_name, base_url, enabled, notes, is_local, auth_type,
                                           created_at, updated_at)
                VALUES (gen_random_uuid(), :kind, :display_name, :base_url, true, '', false, :auth_type,
                        now(), now())
                ON CONFLICT (kind) DO NOTHING
                """
            ),
            {"kind": kind, "display_name": display_name, "base_url": base_url, "auth_type": auth_type},
        )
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
