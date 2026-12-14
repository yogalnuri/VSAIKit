"""Link workflow executions to the project whose agent hierarchy they use."""

from alembic import op
import sqlalchemy as sa

revision = "z06_execution_project"
down_revision = "y05_project_agent_parents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("execution_runs", sa.Column("project_id", sa.Uuid(), nullable=True))
    op.create_index("ix_execution_runs_project_id", "execution_runs", ["project_id"])
    op.create_foreign_key(
        "fk_execution_runs_project_id", "execution_runs", "projects", ["project_id"], ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_execution_runs_project_id", "execution_runs", type_="foreignkey")
    op.drop_index("ix_execution_runs_project_id", table_name="execution_runs")
    op.drop_column("execution_runs", "project_id")
