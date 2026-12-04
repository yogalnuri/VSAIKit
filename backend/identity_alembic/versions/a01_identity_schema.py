"""Create the isolated identity schema.

Revision ID: a01_identity_schema
"""

import sqlalchemy as sa
from alembic import op

revision = "a01_identity_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("full_name", sa.String(255)),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("password_hash", sa.String(255)),
        sa.Column("password_changed_at", sa.DateTime(timezone=True)),
        sa.Column("token_version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "role IN ('administrator', 'manager', 'developer')", name="ck_identity_user_role"
        ),
    )
    op.create_table(
        "groups",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("description", sa.String(500)),
    )
    op.create_table(
        "activations",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_activations_user_id", "activations", ["user_id"])
    op.create_table(
        "group_memberships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("group_id", sa.Uuid(), sa.ForeignKey("groups.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_manager", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("user_id", "group_id", name="uq_identity_membership"),
    )
    op.create_index("ix_group_memberships_user_id", "group_memberships", ["user_id"])
    op.create_index("ix_group_memberships_group_id", "group_memberships", ["group_id"])


def downgrade() -> None:
    op.drop_table("group_memberships")
    op.drop_table("activations")
    op.drop_table("groups")
    op.drop_table("users")
