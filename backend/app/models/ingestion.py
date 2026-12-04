from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import PortableGeometry, PortableJSONB


def utcnow() -> datetime:
    return datetime.now(UTC)


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_archive: Mapped[str] = mapped_column(String(255), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    partial_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejection_reasons: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    quarantined_records: Mapped[list["QuarantinedRecord"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )


class QuarantinedRecord(Base):
    __tablename__ = "quarantined_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_file: Mapped[str] = mapped_column(String(255), nullable=False)
    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    natural_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    raw_payload: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    batch: Mapped["ImportBatch"] = relationship(back_populates="quarantined_records")


class ThermalDetection(Base):
    __tablename__ = "thermal_detections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    detection_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_batches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="firms_offline")
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    geom: Mapped[object] = mapped_column(PortableGeometry("POINT", srid=4326), nullable=False)
    acq_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    acq_time_raw: Mapped[str] = mapped_column(String(64), nullable=False)
    frp_mw: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confidence_level: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    confidence_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    satellite: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    daynight: Mapped[str | None] = mapped_column(String(8), nullable=True)
    is_partial: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    raw_payload: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)

    # Phase 2 fire classification fields
    classification: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    classification_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification_reasons: Mapped[list | None] = mapped_column(PortableJSONB, nullable=True)
    incident_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    heat_source_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)


class EonetEvent(Base):
    __tablename__ = "eonet_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_batches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    geometry_type: Mapped[str] = mapped_column(String(32), nullable=False)
    geom: Mapped[object] = mapped_column(PortableGeometry("GEOMETRY", srid=4326), nullable=False)
    boundary_status: Mapped[str] = mapped_column(String(32), nullable=False)
    raw_payload: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)


class WindTerrainGrid(Base):
    __tablename__ = "wind_terrain_grid"
    __table_args__ = (
        UniqueConstraint("grid_id", "timestamp", name="uq_wind_grid_id_timestamp"),
        Index("ix_wind_grid_ts", "grid_id", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    grid_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_batches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    geom: Mapped[object] = mapped_column(PortableGeometry("POINT", srid=4326), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    wind_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    wind_bearing_deg: Mapped[float] = mapped_column(Float, nullable=False)
    terrain_slope_deg: Mapped[float] = mapped_column(Float, nullable=False)
    fuel_dryness_index: Mapped[float] = mapped_column(Float, nullable=False)
    is_override: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    raw_payload: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)


class Geofence(Base):
    __tablename__ = "geofences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zone_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_batches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    priority: Mapped[str] = mapped_column(String(32), nullable=False)
    priority_rank: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    geom: Mapped[object] = mapped_column(PortableGeometry("POLYGON", srid=4326), nullable=False)
    raw_payload: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)


class UavDepot(Base):
    __tablename__ = "uav_depots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    depot_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_batches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    geom: Mapped[object] = mapped_column(PortableGeometry("POINT", srid=4326), nullable=False)
    uav_model: Mapped[str] = mapped_column(String(128), nullable=False)
    max_battery_min: Mapped[float] = mapped_column(Float, nullable=False)
    cruise_airspeed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    sensor_swath_m: Mapped[float] = mapped_column(Float, nullable=False)
    max_safe_wind_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    mandatory_rtb_reserve_pct: Mapped[float] = mapped_column(Float, nullable=False)
    raw_payload: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)
