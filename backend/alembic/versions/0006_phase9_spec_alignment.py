"""phase9 spec alignment: lifecycle, evidence, teams, alert ack

Revision ID: 0006_phase9
Revises: 0005_phase5
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.db.types import PortableJSONB

revision: str = "0006_phase9"
down_revision: str | None = "0005_phase5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "incidents",
        sa.Column(
            "lifecycle_state",
            sa.String(length=32),
            nullable=False,
            server_default="DETECTED",
        ),
    )
    op.add_column(
        "incidents",
        sa.Column("evidence_breakdown", PortableJSONB(), nullable=False, server_default="{}"),
    )
    op.add_column(
        "incidents",
        sa.Column("citizen_yes_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "incidents",
        sa.Column("citizen_no_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_incidents_lifecycle_state", "incidents", ["lifecycle_state"])

    op.add_column(
        "alert_states",
        sa.Column("suppressed_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "alert_logs",
        sa.Column("suppressed_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "alert_logs",
        sa.Column("acknowledged", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "alert_logs",
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "alert_logs",
        sa.Column("resolved", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.create_table(
        "emergency_teams",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("team_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("station_lat", sa.Float(), nullable=False),
        sa.Column("station_lon", sa.Float(), nullable=False),
        sa.Column("current_lat", sa.Float(), nullable=False),
        sa.Column("current_lon", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("needs_support", sa.Boolean(), nullable=False),
        sa.Column("assigned_incident_id", sa.Integer(), nullable=True),
        sa.Column("eta_min", sa.Float(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["assigned_incident_id"], ["incidents.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("team_code"),
    )
    op.create_index(
        "ix_emergency_teams_assigned_incident_id",
        "emergency_teams",
        ["assigned_incident_id"],
    )
    op.create_index("ix_emergency_teams_status", "emergency_teams", ["status"])
    op.create_index("ix_emergency_teams_team_code", "emergency_teams", ["team_code"])

    op.create_table(
        "citizen_reports",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("confirms_fire", sa.Boolean(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("reporter_lat", sa.Float(), nullable=True),
        sa.Column("reporter_lon", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_citizen_reports_incident_id", "citizen_reports", ["incident_id"])


def downgrade() -> None:
    op.drop_table("citizen_reports")
    op.drop_table("emergency_teams")
    op.drop_column("alert_logs", "resolved")
    op.drop_column("alert_logs", "acknowledged_at")
    op.drop_column("alert_logs", "acknowledged")
    op.drop_column("alert_logs", "suppressed_count")
    op.drop_column("alert_states", "suppressed_count")
    op.drop_index("ix_incidents_lifecycle_state", table_name="incidents")
    op.drop_column("incidents", "citizen_no_count")
    op.drop_column("incidents", "citizen_yes_count")
    op.drop_column("incidents", "evidence_breakdown")
    op.drop_column("incidents", "lifecycle_state")
