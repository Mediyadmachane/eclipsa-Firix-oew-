from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import PortableJSONB


def utcnow() -> datetime:
    return datetime.now(UTC)


class UavMission(Base):
    __tablename__ = "uav_missions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mission_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    depot_id: Mapped[int] = mapped_column(
        ForeignKey("uav_depots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    depot_code: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PLANNED", index=True)
    feasibility_status: Mapped[str] = mapped_column(String(32), nullable=False)
    coverage_type: Mapped[str] = mapped_column(String(32), nullable=False, default="NONE")
    reasons: Mapped[list] = mapped_column(PortableJSONB, nullable=False, default=list)
    waypoints: Mapped[list] = mapped_column(PortableJSONB, nullable=False, default=list)
    planned_distance_km: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    planned_duration_min: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    estimated_battery_used_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    planned_coverage_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Live telemetry state (SIMULATED)
    current_lat: Mapped[float] = mapped_column(Float, nullable=False)
    current_lon: Mapped[float] = mapped_column(Float, nullable=False)
    current_heading_deg: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    current_ground_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    current_battery_pct: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    current_waypoint_idx: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_phase: Mapped[str] = mapped_column(String(32), nullable=False, default="STANDBY")
    achieved_coverage_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    wind_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    downwind_bearing_deg: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    headwind_kmh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    crosswind_kmh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    trail: Mapped[list] = mapped_column(PortableJSONB, nullable=False, default=list)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class DecisionLog(Base):
    __tablename__ = "decision_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mission_id: Mapped[int | None] = mapped_column(
        ForeignKey("uav_missions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    incident_id: Mapped[int | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=True, index=True
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
