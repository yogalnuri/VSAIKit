"""Persist explicitly linked OIDC identities.

Revision ID: a04_external_identity
Revises: a03_resource_grants
"""

import sqlalchemy as sa
from alembic import op

revision = "a04_external_identity"
down_revision = "a03_resource_grants"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "external_identity_bindings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("issuer", sa.String(512), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.UniqueConstraint("issuer", "subject", name="uq_external_identity_issuer_subject"),
    )
    op.create_index("ix_external_identity_bindings_user_id", "external_identity_bindings", ["user_id"])


def downgrade() -> None:
    op.execute("LOCK TABLE external_identity_bindings IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM external_identity_bindings)")).scalar():
        raise RuntimeError("Cannot downgrade while external identity bindings exist")
    op.drop_table("external_identity_bindings")
