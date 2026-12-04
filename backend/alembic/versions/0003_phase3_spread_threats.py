"""phase3 spread and threats

Revision ID: 0003_phase3
Revises: 0002_phase2
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.db.types import PortableGeometry

revision: str = "0003_phase3"
down_revision: str | None = "0002_phase2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    op.create_table(
        "spread_projections",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("horizon_hours", sa.Float(), nullable=False),
        sa.Column("reference_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("grid_id", sa.String(length=64), nullable=True),
        sa.Column("wind_speed_kmh", sa.Float(), nullable=False),
        sa.Column("wind_bearing_deg", sa.Float(), nullable=False),
        sa.Column("downwind_bearing_deg", sa.Float(), nullable=False),
        sa.Column("terrain_slope_deg", sa.Float(), nullable=False),
        sa.Column("fuel_dryness_index", sa.Float(), nullable=False),
        sa.Column("spread_rate_kmh", sa.Float(), nullable=False),
        sa.Column("length_to_breadth", sa.Float(), nullable=False),
        sa.Column("head_distance_km", sa.Float(), nullable=False),
        sa.Column("backing_distance_km", sa.Float(), nullable=False),
        sa.Column("area_km2", sa.Float(), nullable=False),
        sa.Column("boundary_status", sa.String(length=32), nullable=False),
        sa.Column("geom", PortableGeometry("POLYGON", srid=4326), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_spread_projections_incident_id", "spread_projections", ["incident_id"])

    op.create_table(
        "threat_assessments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("geofence_id", sa.Integer(), nullable=False),
        sa.Column("zone_id", sa.String(length=128), nullable=False),
        sa.Column("zone_name", sa.String(length=255), nullable=False),
        sa.Column("priority", sa.String(length=32), nullable=False),
        sa.Column("priority_rank", sa.Integer(), nullable=False),
        sa.Column("intersects_now", sa.Boolean(), nullable=False),
        sa.Column("intersects_1h", sa.Boolean(), nullable=False),
        sa.Column("intersects_3h", sa.Boolean(), nullable=False),
        sa.Column("intersects_6h", sa.Boolean(), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.Column("eti_hours", sa.Float(), nullable=True),
        sa.Column("downwind_bearing_deg", sa.Float(), nullable=False),
        sa.Column("spread_rate_kmh", sa.Float(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["geofence_id"], ["geofences.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_threat_assessments_geofence_id", "threat_assessments", ["geofence_id"])
    op.create_index("ix_threat_assessments_incident_id", "threat_assessments", ["incident_id"])

    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_spread_projections_geom_gist "
            "ON spread_projections USING GIST (geom)"
        )


def downgrade() -> None:
    op.drop_table("threat_assessments")
    op.drop_table("spread_projections")
