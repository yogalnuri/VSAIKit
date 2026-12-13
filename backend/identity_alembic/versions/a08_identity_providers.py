"""Persist administrator-managed OIDC providers."""

from alembic import op
import sqlalchemy as sa

revision = "a08_identity_providers"
down_revision = "a07_user_resource_grants"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "identity_providers",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("issuer", sa.String(512), nullable=False, unique=True),
        sa.Column("client_id", sa.String(512), nullable=False),
        sa.Column("encrypted_secret", sa.Text(), nullable=False),
        sa.Column("token_auth_method", sa.String(32), nullable=False),
        sa.Column("pkce_s256_supported", sa.Boolean(), nullable=False),
        sa.Column("trust_email_claim", sa.Boolean(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT count(*) FROM identity_providers")).scalar():
        raise RuntimeError("Cannot downgrade with configured identity providers")
    op.drop_table("identity_providers")
