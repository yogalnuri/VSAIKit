"""Per-user session duration in minutes; NULL uses the global default.

Revision ID: a05_session_duration
Revises: a04_external_identity
"""

import sqlalchemy as sa
from alembic import op

revision = "a05_session_duration"
down_revision = "a04_external_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("session_minutes", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "session_minutes")
