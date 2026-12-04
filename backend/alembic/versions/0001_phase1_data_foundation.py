"""phase1 data foundation

Revision ID: 0001_phase1
Revises:
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.db.types import PortableGeometry, PortableJSONB

revision: str = "0001_phase1"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "import_batches",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source_archive", sa.String(length=255), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("total_rows", sa.Integer(), nullable=False),
        sa.Column("valid_rows", sa.Integer(), nullable=False),
        sa.Column("partial_rows", sa.Integer(), nullable=False),
        sa.Column("duplicate_rows", sa.Integer(), nullable=False),
        sa.Column("rejected_rows", sa.Integer(), nullable=False),
        sa.Column("rejection_reasons", PortableJSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_import_batches_file_hash", "import_batches", ["file_hash"])

    op.create_table(
        "quarantined_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("source_file", sa.String(length=255), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=True),
        sa.Column("natural_key", sa.String(length=255), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("raw_payload", PortableJSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["import_batches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_quarantined_records_batch_id", "quarantined_records", ["batch_id"])

    op.create_table(
        "thermal_detections",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("detection_id", sa.String(length=128), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("geom", PortableGeometry("POINT", srid=4326), nullable=False),
        sa.Column("acq_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acq_time_raw", sa.String(length=64), nullable=False),
        sa.Column("frp_mw", sa.Float(), nullable=True),
        sa.Column("confidence_raw", sa.String(length=64), nullable=True),
        sa.Column("confidence_level", sa.String(length=16), nullable=True),
        sa.Column("confidence_pct", sa.Float(), nullable=True),
        sa.Column("satellite", sa.String(length=64), nullable=True),
        sa.Column("daynight", sa.String(length=8), nullable=True),
        sa.Column("is_partial", sa.Boolean(), nullable=False),
        sa.Column("raw_payload", PortableJSONB(), nullable=False),
        sa.Column("classification", sa.String(length=32), nullable=True),
        sa.Column("classification_score", sa.Float(), nullable=True),
        sa.Column("classification_reasons", PortableJSONB(), nullable=True),
        sa.Column("incident_id", sa.Integer(), nullable=True),
        sa.Column("heat_source_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["batch_id"], ["import_batches.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("detection_id"),
    )
    op.create_index("ix_thermal_detections_acq_time", "thermal_detections", ["acq_time"])
    op.create_index(
        "ix_thermal_detections_classification", "thermal_detections", ["classification"]
    )
    op.create_index("ix_thermal_detections_detection_id", "thermal_detections", ["detection_id"])
    op.create_index("ix_thermal_detections_incident_id", "thermal_detections", ["incident_id"])
    op.create_index("ix_thermal_detections_satellite", "thermal_detections", ["satellite"])

    op.create_table(
        "eonet_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("event_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("geometry_type", sa.String(length=32), nullable=False),
        sa.Column("geom", PortableGeometry("GEOMETRY", srid=4326), nullable=False),
        sa.Column("boundary_status", sa.String(length=32), nullable=False),
        sa.Column("raw_payload", PortableJSONB(), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["import_batches.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id"),
    )
    op.create_index("ix_eonet_events_category", "eonet_events", ["category"])
    op.create_index("ix_eonet_events_event_date", "eonet_events", ["event_date"])
    op.create_index("ix_eonet_events_event_id", "eonet_events", ["event_id"])

    op.create_table(
        "wind_terrain_grid",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("grid_id", sa.String(length=64), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("geom", PortableGeometry("POINT", srid=4326), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("wind_speed_kmh", sa.Float(), nullable=False),
        sa.Column("wind_bearing_deg", sa.Float(), nullable=False),
        sa.Column("terrain_slope_deg", sa.Float(), nullable=False),
        sa.Column("fuel_dryness_index", sa.Float(), nullable=False),
        sa.Column("is_override", sa.Boolean(), nullable=False),
        sa.Column("raw_payload", PortableJSONB(), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["import_batches.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("grid_id", "timestamp", name="uq_wind_grid_id_timestamp"),
    )
    op.create_index("ix_wind_grid_ts", "wind_terrain_grid", ["grid_id", "timestamp"])

    op.create_table(
        "geofences",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("zone_id", sa.String(length=128), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("priority", sa.String(length=32), nullable=False),
        sa.Column("priority_rank", sa.Integer(), nullable=False),
        sa.Column("geom", PortableGeometry("POLYGON", srid=4326), nullable=False),
        sa.Column("raw_payload", PortableJSONB(), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["import_batches.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("zone_id"),
    )
    op.create_index("ix_geofences_zone_id", "geofences", ["zone_id"])

    op.create_table(
        "uav_depots",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("depot_id", sa.String(length=128), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("geom", PortableGeometry("POINT", srid=4326), nullable=False),
        sa.Column("uav_model", sa.String(length=128), nullable=False),
        sa.Column("max_battery_min", sa.Float(), nullable=False),
        sa.Column("cruise_airspeed_kmh", sa.Float(), nullable=False),
        sa.Column("sensor_swath_m", sa.Float(), nullable=False),
        sa.Column("max_safe_wind_kmh", sa.Float(), nullable=False),
        sa.Column("mandatory_rtb_reserve_pct", sa.Float(), nullable=False),
        sa.Column("raw_payload", PortableJSONB(), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["import_batches.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("depot_id"),
    )
    op.create_index("ix_uav_depots_depot_id", "uav_depots", ["depot_id"])

    if bind.dialect.name == "postgresql":
        for tbl in (
            "thermal_detections",
            "eonet_events",
            "wind_terrain_grid",
            "geofences",
            "uav_depots",
        ):
            op.execute(f"CREATE INDEX IF NOT EXISTS ix_{tbl}_geom_gist ON {tbl} USING GIST (geom)")


def downgrade() -> None:
    op.drop_table("uav_depots")
    op.drop_table("geofences")
    op.drop_table("wind_terrain_grid")
    op.drop_table("eonet_events")
    op.drop_table("thermal_detections")
    op.drop_table("quarantined_records")
    op.drop_table("import_batches")
