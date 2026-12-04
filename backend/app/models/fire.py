from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import PortableGeometry, PortableJSONB


def utcnow() -> datetime:
    return datetime.now(UTC)


class HeatSource(Base):
    __tablename__ = "heat_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    centroid_lat: Mapped[float] = mapped_column(Float, nullable=False)
    centroid_lon: Mapped[float] = mapped_column(Float, nullable=False)
    geom: Mapped[object] = mapped_column(PortableGeometry("POINT", srid=4326), nullable=False)
    detection_count: Mapped[int] = mapped_column(Integer, nullable=False)
    distinct_days: Mapped[int] = mapped_column(Integer, nullable=False)
    distinct_passes: Mapped[int] = mapped_column(Integer, nullable=False)
    mean_frp_mw: Mapped[float | None] = mapped_column(Float, nullable=True)
    frp_cv: Mapped[float | None] = mapped_column(Float, nullable=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reasons: Mapped[list] = mapped_column(PortableJSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE", index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="LOW", index=True)
    # Scientific honesty: satellite cluster footprints are ALWAYS "estimated" unless
    # explicitly replaced/sourced from a verified perimeter polygon.
    boundary_status: Mapped[str] = mapped_column(String(32), nullable=False, default="estimated")
    centroid_lat: Mapped[float] = mapped_column(Float, nullable=False)
    centroid_lon: Mapped[float] = mapped_column(Float, nullable=False)
    footprint_geom: Mapped[object] = mapped_column(
        PortableGeometry("POLYGON", srid=4326), nullable=False
    )
    area_km2: Mapped[float] = mapped_column(Float, nullable=False)
    detection_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_frp_mw: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    max_frp_mw: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    eonet_event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    eonet_match_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    eonet_boundary_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    lifecycle_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="DETECTED", index=True
    )
    evidence_breakdown: Mapped[dict] = mapped_column(
        PortableJSONB, nullable=False, default=dict
    )
    citizen_yes_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    citizen_no_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    snapshots: Mapped[list["IncidentSnapshot"]] = relationship(
        back_populates="incident",
        cascade="all, delete-orphan",
        order_by="IncidentSnapshot.window_start.asc()",
    )


class IncidentSnapshot(Base):
    __tablename__ = "incident_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    centroid_lat: Mapped[float] = mapped_column(Float, nullable=False)
    centroid_lon: Mapped[float] = mapped_column(Float, nullable=False)
    footprint_geom: Mapped[object] = mapped_column(
        PortableGeometry("POLYGON", srid=4326), nullable=False
    )
    area_km2: Mapped[float] = mapped_column(Float, nullable=False)
    detection_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_frp_mw: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    max_frp_mw: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    area_delta_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    centroid_drift_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    frp_delta_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    trend: Mapped[str] = mapped_column(String(32), nullable=False, default="NEW")

    incident: Mapped["Incident"] = relationship(back_populates="snapshots")
