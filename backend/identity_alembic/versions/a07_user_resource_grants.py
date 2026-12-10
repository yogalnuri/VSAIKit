"""Allow direct user grants on resources.

Revision ID: a07_user_resource_grants
Revises: a06_project_grants
"""

import sqlalchemy as sa
from alembic import op

revision = "a07_user_resource_grants"
down_revision = "a06_project_grants"
branch_labels = None
depends_on = None

TARGET_CHECK = "ck_identity_resource_grant_target"
USER_UNIQUE = "uq_identity_user_resource_grant"


def upgrade() -> None:
    op.alter_column("resource_grants", "group_id", existing_type=sa.Uuid(), nullable=True)
    op.add_column(
        "resource_grants",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
    )
    op.create_index("ix_resource_grants_user_id", "resource_grants", ["user_id"])
    op.create_unique_constraint(USER_UNIQUE, "resource_grants", ["user_id", "resource_type", "resource_id"])
    op.create_check_constraint(TARGET_CHECK, "resource_grants", "(group_id IS NULL) <> (user_id IS NULL)")


def downgrade() -> None:
    op.execute("DELETE FROM resource_grants WHERE user_id IS NOT NULL")
    op.drop_constraint(TARGET_CHECK, "resource_grants", type_="check")
    op.drop_constraint(USER_UNIQUE, "resource_grants", type_="unique")
    op.drop_index("ix_resource_grants_user_id", table_name="resource_grants")
    op.drop_column("resource_grants", "user_id")
    op.alter_column("resource_grants", "group_id", existing_type=sa.Uuid(), nullable=False)
