"""Add database query & spatial performance indexes.

Revision ID: 0008_phase11
Revises: 0007_phase10
Create Date: 2026-12-04
"""

from __future__ import annotations

from sqlalchemy import text

from alembic import op

revision = "0008_phase11"
down_revision = "0007_phase10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_thermal_detections_lat_lon",
        "thermal_detections",
        ["latitude", "longitude"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_incidents_status_severity",
        "incidents",
        ["status", "severity"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_public_warnings_status_pub",
        "public_warnings",
        ["status", "published_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_interventions_team_status",
        "interventions",
        ["team_id", "status"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_notifications_role_read_created",
        "notifications",
        ["target_role", "is_read", "created_at"],
        unique=False,
        if_not_exists=True,
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        try:
            ver = bind.execute(text("SELECT PostGIS_Version()")).scalar()
            if ver:
                op.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_incidents_footprint_gist "
                        "ON incidents USING GIST (footprint_geom)"
                    )
                )
        except Exception:
            pass


def downgrade() -> None:
    op.drop_index("ix_notifications_role_read_created", table_name="notifications")
    op.drop_index("ix_interventions_team_status", table_name="interventions")
    op.drop_index("ix_public_warnings_status_pub", table_name="public_warnings")
    op.drop_index("ix_incidents_status_severity", table_name="incidents")
    op.drop_index("ix_thermal_detections_lat_lon", table_name="thermal_detections")
