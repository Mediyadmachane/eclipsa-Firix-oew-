from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import PortableGeometry


def utcnow() -> datetime:
    return datetime.now(UTC)


class SpreadProjection(Base):
    __tablename__ = "spread_projections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    horizon_hours: Mapped[float] = mapped_column(Float, nullable=False)
    reference_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    grid_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    wind_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    wind_bearing_deg: Mapped[float] = mapped_column(Float, nullable=False)
    downwind_bearing_deg: Mapped[float] = mapped_column(Float, nullable=False)
    terrain_slope_deg: Mapped[float] = mapped_column(Float, nullable=False)
    fuel_dryness_index: Mapped[float] = mapped_column(Float, nullable=False)
    spread_rate_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    length_to_breadth: Mapped[float] = mapped_column(Float, nullable=False)
    head_distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    backing_distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    area_km2: Mapped[float] = mapped_column(Float, nullable=False)
    boundary_status: Mapped[str] = mapped_column(String(32), nullable=False, default="estimated")
    geom: Mapped[object] = mapped_column(PortableGeometry("POLYGON", srid=4326), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class ThreatAssessment(Base):
    __tablename__ = "threat_assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    geofence_id: Mapped[int] = mapped_column(
        ForeignKey("geofences.id", ondelete="CASCADE"), nullable=False, index=True
    )
    zone_id: Mapped[str] = mapped_column(String(128), nullable=False)
    zone_name: Mapped[str] = mapped_column(String(255), nullable=False)
    priority: Mapped[str] = mapped_column(String(32), nullable=False)
    priority_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    intersects_now: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    intersects_1h: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    intersects_3h: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    intersects_6h: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    eti_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    downwind_bearing_deg: Mapped[float] = mapped_column(Float, nullable=False)
    spread_rate_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
