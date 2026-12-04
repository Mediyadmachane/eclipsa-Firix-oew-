"""Persist versioned candidate thermal clusters and per-detection assignments."""

from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    for statement in Path(__file__).with_suffix(".sql").read_text().split(";"):
        if statement.strip():
            op.execute(statement)


def downgrade() -> None:
    for table in ("cluster_assignments", "candidate_clusters", "cluster_runs"):
        op.drop_table(table)
