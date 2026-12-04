"""phase2 fire incidents

Revision ID: 0002_phase2
Revises: 0001_phase1
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.db.types import PortableGeometry, PortableJSONB

revision: str = "0002_phase2"
down_revision: str | None = "0001_phase1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()

    op.create_table(
        "heat_sources",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source_key", sa.String(length=64), nullable=False),
        sa.Column("centroid_lat", sa.Float(), nullable=False),
        sa.Column("centroid_lon", sa.Float(), nullable=False),
        sa.Column("geom", PortableGeometry("POINT", srid=4326), nullable=False),
        sa.Column("detection_count", sa.Integer(), nullable=False),
        sa.Column("distinct_days", sa.Integer(), nullable=False),
        sa.Column("distinct_passes", sa.Integer(), nullable=False),
        sa.Column("mean_frp_mw", sa.Float(), nullable=True),
        sa.Column("frp_cv", sa.Float(), nullable=True),
        sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reasons", PortableJSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_key"),
    )
    op.create_index("ix_heat_sources_source_key", "heat_sources", ["source_key"])

    op.create_table(
        "incidents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("boundary_status", sa.String(length=32), nullable=False),
        sa.Column("centroid_lat", sa.Float(), nullable=False),
        sa.Column("centroid_lon", sa.Float(), nullable=False),
        sa.Column("footprint_geom", PortableGeometry("POLYGON", srid=4326), nullable=False),
        sa.Column("area_km2", sa.Float(), nullable=False),
        sa.Column("detection_count", sa.Integer(), nullable=False),
        sa.Column("total_frp_mw", sa.Float(), nullable=False),
        sa.Column("max_frp_mw", sa.Float(), nullable=False),
        sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("eonet_event_id", sa.String(length=128), nullable=True),
        sa.Column("eonet_match_distance_km", sa.Float(), nullable=True),
        sa.Column("eonet_boundary_status", sa.String(length=32), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("incident_code"),
    )
    op.create_index("ix_incidents_incident_code", "incidents", ["incident_code"])
    op.create_index("ix_incidents_severity", "incidents", ["severity"])
    op.create_index("ix_incidents_status", "incidents", ["status"])

    op.create_table(
        "incident_snapshots",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("incident_id", sa.Integer(), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("centroid_lat", sa.Float(), nullable=False),
        sa.Column("centroid_lon", sa.Float(), nullable=False),
        sa.Column("footprint_geom", PortableGeometry("POLYGON", srid=4326), nullable=False),
        sa.Column("area_km2", sa.Float(), nullable=False),
        sa.Column("detection_count", sa.Integer(), nullable=False),
        sa.Column("total_frp_mw", sa.Float(), nullable=False),
        sa.Column("max_frp_mw", sa.Float(), nullable=False),
        sa.Column("area_delta_pct", sa.Float(), nullable=True),
        sa.Column("centroid_drift_km", sa.Float(), nullable=True),
        sa.Column("frp_delta_pct", sa.Float(), nullable=True),
        sa.Column("trend", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_incident_snapshots_incident_id", "incident_snapshots", ["incident_id"])

    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_heat_sources_geom_gist ON heat_sources USING GIST (geom)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_incidents_footprint_gist "
            "ON incidents USING GIST (footprint_geom)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_incident_snapshots_footprint_gist "
            "ON incident_snapshots USING GIST (footprint_geom)"
        )


def downgrade() -> None:
    op.drop_table("incident_snapshots")
    op.drop_table("incidents")
    op.drop_table("heat_sources")
