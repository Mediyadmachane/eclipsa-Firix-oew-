from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import PortableJSONB


def utcnow() -> datetime:
    return datetime.now(UTC)


class EmergencyTeam(Base):
    __tablename__ = "emergency_teams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    team_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    station_lat: Mapped[float] = mapped_column(Float, nullable=False)
    station_lon: Mapped[float] = mapped_column(Float, nullable=False)
    current_lat: Mapped[float] = mapped_column(Float, nullable=False)
    current_lon: Mapped[float] = mapped_column(Float, nullable=False)
    # AVAILABLE | ASSIGNED | EN_ROUTE | ON_SCENE | RETURNING | COMPLETED
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="AVAILABLE", index=True)
    needs_support: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    assigned_incident_id: Mapped[int | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    eta_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    route_coords: Mapped[list | None] = mapped_column(PortableJSONB, nullable=True)
    route_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    route_steps: Mapped[list | None] = mapped_column(PortableJSONB, nullable=True)
    route_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class CitizenReport(Base):
    __tablename__ = "citizen_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=True, index=True
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="FIRE_SIGHTING")
    confirms_fire: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reporter_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    reporter_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    admin_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    region: Mapped[str | None] = mapped_column(String(128), nullable=True)
    location_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    contact_info: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attachment_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attachment_data: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_history: Mapped[list] = mapped_column(PortableJSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
