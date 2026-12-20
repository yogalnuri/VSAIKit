"""Add additional fixed AI providers (cloud platforms, aggregators and gateways)."""

from alembic import op
import sqlalchemy as sa

revision = "g01_additional_ai_providers"
down_revision = "f01_github_copilot_provider"
branch_labels = None
depends_on = None

# (kind, display_name, base_url, auth_type)
ADDITIONAL_PROVIDERS = [
    ("microsoft_foundry", "Microsoft Foundry (Azure AI)", None, "api_key_or_entra_id"),
    ("google_vertex_ai", "Google Vertex AI", None, "google_cloud_auth"),
    ("huggingface", "Hugging Face Inference Providers", "https://router.huggingface.co/v1", "api_key"),
    ("vercel_ai_gateway", "Vercel AI Gateway", "https://ai-gateway.vercel.sh/v1", "api_key"),
    ("nvidia_nim", "NVIDIA API Catalog / NIM", "https://integrate.api.nvidia.com/v1", "api_key"),
    ("fireworks", "Fireworks AI", "https://api.fireworks.ai/inference/v1", "api_key"),
    ("groq", "Groq Cloud", "https://api.groq.com/openai/v1", "api_key"),
    ("cloudflare_ai_gateway", "Cloudflare AI Gateway", None, "gateway_configuration"),
    ("litellm", "LiteLLM Proxy", None, "endpoint_optional_key"),
    ("portkey", "Portkey", "https://api.portkey.ai/v1", "api_key"),
    ("helicone", "Helicone AI Gateway", "https://ai-gateway.helicone.ai", "gateway_configuration"),
]


def upgrade() -> None:
    conn = op.get_bind()
    for kind, display_name, base_url, auth_type in ADDITIONAL_PROVIDERS:
        conn.execute(
            sa.text(
                """
                INSERT INTO llm_providers (id, kind, display_name, base_url, enabled, notes, is_local, auth_type,
                                           created_at, updated_at)
                VALUES (gen_random_uuid(), :kind, :display_name, :base_url, true, '', false, :auth_type,
                        now(), now())
                ON CONFLICT (kind) DO UPDATE SET display_name = EXCLUDED.display_name,
                    base_url = EXCLUDED.base_url, is_local = EXCLUDED.is_local, auth_type = EXCLUDED.auth_type
                """
            ),
            {"kind": kind, "display_name": display_name, "base_url": base_url, "auth_type": auth_type},
        )


def downgrade() -> None:
    kinds = [row[0] for row in ADDITIONAL_PROVIDERS]
    op.execute(sa.text("DELETE FROM project_llm_providers WHERE provider_kind IN :kinds").bindparams(
        sa.bindparam("kinds", value=tuple(kinds), expanding=True)
    ))
    op.execute(sa.text("DELETE FROM llm_providers WHERE kind IN :kinds").bindparams(
        sa.bindparam("kinds", value=tuple(kinds), expanding=True)
    ))
