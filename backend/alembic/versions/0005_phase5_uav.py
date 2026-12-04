"""phase5 uav missions and decision logs

Revision ID: 0005_phase5
Revises: 0004_phase4
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.db.types import PortableJSONB

revision: str = "0005_phase5"
down_revision: str | None = "0004_phase4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "uav_missions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("mission_code", sa.String(length=64), nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("depot_id", sa.Integer(), nullable=False),
        sa.Column("depot_code", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("feasibility_status", sa.String(length=32), nullable=False),
        sa.Column("coverage_type", sa.String(length=32), nullable=False),
        sa.Column("reasons", PortableJSONB(), nullable=False),
        sa.Column("waypoints", PortableJSONB(), nullable=False),
        sa.Column("planned_distance_km", sa.Float(), nullable=False),
        sa.Column("planned_duration_min", sa.Float(), nullable=False),
        sa.Column("estimated_battery_used_pct", sa.Float(), nullable=False),
        sa.Column("planned_coverage_pct", sa.Float(), nullable=False),
        sa.Column("current_lat", sa.Float(), nullable=False),
        sa.Column("current_lon", sa.Float(), nullable=False),
        sa.Column("current_heading_deg", sa.Float(), nullable=False),
        sa.Column("current_ground_speed_kmh", sa.Float(), nullable=False),
        sa.Column("current_battery_pct", sa.Float(), nullable=False),
        sa.Column("current_waypoint_idx", sa.Integer(), nullable=False),
        sa.Column("current_phase", sa.String(length=32), nullable=False),
        sa.Column("achieved_coverage_pct", sa.Float(), nullable=False),
        sa.Column("wind_speed_kmh", sa.Float(), nullable=False),
        sa.Column("downwind_bearing_deg", sa.Float(), nullable=False),
        sa.Column("headwind_kmh", sa.Float(), nullable=False),
        sa.Column("crosswind_kmh", sa.Float(), nullable=False),
        sa.Column("trail", PortableJSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["depot_id"], ["uav_depots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("mission_code"),
    )
    op.create_index("ix_uav_missions_depot_id", "uav_missions", ["depot_id"])
    op.create_index("ix_uav_missions_incident_id", "uav_missions", ["incident_id"])
    op.create_index("ix_uav_missions_mission_code", "uav_missions", ["mission_code"])
    op.create_index("ix_uav_missions_status", "uav_missions", ["status"])

    op.create_table(
        "decision_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("mission_id", sa.Integer(), nullable=True),
        sa.Column("incident_id", sa.Integer(), nullable=True),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("details", PortableJSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["mission_id"], ["uav_missions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_decision_logs_created_at", "decision_logs", ["created_at"])
    op.create_index("ix_decision_logs_decision", "decision_logs", ["decision"])
    op.create_index("ix_decision_logs_incident_id", "decision_logs", ["incident_id"])
    op.create_index("ix_decision_logs_mission_id", "decision_logs", ["mission_id"])


def downgrade() -> None:
    op.drop_table("decision_logs")
    op.drop_table("uav_missions")
