"""Store reusable skill packages as data.

Revision ID: e20131bda722
Revises: d7b31971b422
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e20131bda722"
down_revision = "d7b31971b422"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "skill_packages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("format", sa.String(32), nullable=False),
        sa.Column("entrypoint", sa.String(512), nullable=False),
        sa.Column("files", postgresql.JSONB(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "format IN ('agent_skill', 'copilot_instructions', 'generic_instructions')",
            name="ck_skill_package_format",
        ),
    )


def downgrade() -> None:
    op.drop_table("skill_packages")
