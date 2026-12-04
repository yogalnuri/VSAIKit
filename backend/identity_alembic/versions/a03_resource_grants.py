"""Add group resource authorizations.

Revision ID: a03_resource_grants
Revises: a02_login_lockout
"""

import sqlalchemy as sa
from alembic import op

revision = "a03_resource_grants"
down_revision = "a02_login_lockout"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "resource_grants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("group_id", sa.Uuid(), sa.ForeignKey("groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("resource_type", sa.String(20), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.UniqueConstraint("group_id", "resource_type", "resource_id", name="uq_identity_resource_grant"),
        sa.CheckConstraint(
            "resource_type IN ('agent', 'prompt', 'model', 'skill', 'mcp')",
            name="ck_identity_resource_type",
        ),
    )
    op.create_index("ix_resource_grants_group_id", "resource_grants", ["group_id"])
    op.create_index("ix_resource_grants_resource_id", "resource_grants", ["resource_id"])


def downgrade() -> None:
    op.drop_table("resource_grants")
