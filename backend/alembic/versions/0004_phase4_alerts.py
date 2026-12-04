"""phase4 smart alerts

Revision ID: 0004_phase4
Revises: 0003_phase3
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.db.types import PortableJSONB

revision: str = "0004_phase4"
down_revision: str | None = "0003_phase3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "alert_states",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("alert_type", sa.String(length=32), nullable=False),
        sa.Column("zone_key", sa.String(length=128), nullable=False),
        sa.Column("last_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("last_notified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_area_km2", sa.Float(), nullable=True),
        sa.Column("last_frp_mw", sa.Float(), nullable=True),
        sa.Column("last_severity", sa.String(length=16), nullable=True),
        sa.Column("last_eti_hours", sa.Float(), nullable=True),
        sa.Column("last_eti_band", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "incident_id", "alert_type", "zone_key", name="uq_alert_state_inc_type_zone"
        ),
    )
    op.create_index("ix_alert_states_incident_id", "alert_states", ["incident_id"])

    op.create_table(
        "alert_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("incident_code", sa.String(length=64), nullable=False),
        sa.Column("alert_type", sa.String(length=32), nullable=False),
        sa.Column("zone_id", sa.String(length=128), nullable=True),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("suppression_reason", sa.String(length=128), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("details", PortableJSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_alert_logs_alert_type", "alert_logs", ["alert_type"])
    op.create_index("ix_alert_logs_created_at", "alert_logs", ["created_at"])
    op.create_index("ix_alert_logs_incident_id", "alert_logs", ["incident_id"])
    op.create_index("ix_alert_logs_status", "alert_logs", ["status"])


def downgrade() -> None:
    op.drop_table("alert_logs")
    op.drop_table("alert_states")
