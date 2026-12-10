"""Allow group grants on projects.

Revision ID: a06_project_grants
Revises: a05_session_duration
"""

from alembic import op

revision = "a06_project_grants"
down_revision = "a05_session_duration"
branch_labels = None
depends_on = None

CONSTRAINT = "ck_identity_resource_type"


def upgrade() -> None:
    op.drop_constraint(CONSTRAINT, "resource_grants", type_="check")
    op.create_check_constraint(
        CONSTRAINT, "resource_grants",
        "resource_type IN ('agent', 'prompt', 'model', 'skill', 'mcp', 'project')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM resource_grants WHERE resource_type = 'project'")
    op.drop_constraint(CONSTRAINT, "resource_grants", type_="check")
    op.create_check_constraint(
        CONSTRAINT, "resource_grants",
        "resource_type IN ('agent', 'prompt', 'model', 'skill', 'mcp')",
    )
