"""Initial PostGIS schema. SQL is frozen independently of current ORM models."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    for statement in Path(__file__).with_suffix(".sql").read_text().split(";"):
        if statement.strip():
            op.execute(statement)


def downgrade():
    for table in (
        "event_geometries",
        "natural_events",
        "thermal_detections",
        "environmental_observations",
        "protected_geofences",
        "uav_depots",
        "raw_source_records",
        "ingestion_runs",
    ):
        op.drop_table(table)
