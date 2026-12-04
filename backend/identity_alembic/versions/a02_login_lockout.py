"""Record unsuccessful sign-in attempts.

Revision ID: a02_login_lockout
Revises: a01_identity_schema
"""

import sqlalchemy as sa
from alembic import op

revision = "a02_login_lockout"
down_revision = "a01_identity_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("failed_attempts", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True)))
    op.alter_column("users", "failed_attempts", server_default=None)


def downgrade() -> None:
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_attempts")
