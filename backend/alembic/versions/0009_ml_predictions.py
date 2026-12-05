"""Add ml_predictions table for cached ML feature & inference records.

Revision ID: 0009_ml_predictions
Revises: 0008_phase11
Create Date: 2026-12-05
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0009_ml_predictions"
down_revision = "0008_phase11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ml_predictions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=True),
        sa.Column("cluster_key", sa.String(length=128), nullable=False),
        sa.Column(
            "schema_version",
            sa.String(length=64),
            nullable=False,
            server_default="cluster-close-v1",
        ),
        sa.Column("model_version", sa.String(length=128), nullable=True),
        sa.Column(
            "inference_status",
            sa.String(length=32),
            nullable=False,
            server_default="not_trained",
        ),
        sa.Column("predicted_label", sa.String(length=64), nullable=True),
        sa.Column("probabilities", sa.JSON(), nullable=True),
        sa.Column("prototype_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("prototype_components", sa.JSON(), nullable=False),
        sa.Column("feature_vector", sa.JSON(), nullable=False),
        sa.Column("missing_fields", sa.JSON(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ml_predictions_incident_id", "ml_predictions", ["incident_id"])
    op.create_index("ix_ml_predictions_cluster_key", "ml_predictions", ["cluster_key"])
    op.create_index("ix_ml_predictions_created_at", "ml_predictions", ["created_at"])
    op.create_index(
        "ix_ml_predictions_incident_created",
        "ml_predictions",
        ["incident_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_ml_predictions_incident_created", table_name="ml_predictions")
    op.drop_index("ix_ml_predictions_created_at", table_name="ml_predictions")
    op.drop_index("ix_ml_predictions_cluster_key", table_name="ml_predictions")
    op.drop_index("ix_ml_predictions_incident_id", table_name="ml_predictions")
    op.drop_table("ml_predictions")
