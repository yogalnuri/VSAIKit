"""Add read/write access level to resource grants."""

from alembic import op
import sqlalchemy as sa

revision = "a09_grant_access_level"
down_revision = "a08_identity_providers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("resource_grants") as batch:
        batch.add_column(sa.Column("access_level", sa.String(10), server_default="write", nullable=False))
        batch.create_check_constraint(
            "ck_identity_resource_grant_access", "access_level IN ('read', 'write')"
        )


def downgrade() -> None:
    with op.batch_alter_table("resource_grants") as batch:
        batch.drop_constraint("ck_identity_resource_grant_access", type_="check")
        batch.drop_column("access_level")
