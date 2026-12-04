from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import PortableJSONB


def utcnow() -> datetime:
    return datetime.now(UTC)


class AlertState(Base):
    __tablename__ = "alert_states"
    __table_args__ = (
        UniqueConstraint(
            "incident_id", "alert_type", "zone_key", name="uq_alert_state_inc_type_zone"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)
    zone_key: Mapped[str] = mapped_column(String(128), nullable=False, default="__INCIDENT__")
    last_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    last_notified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_area_km2: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_frp_mw: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_severity: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_eti_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_eti_band: Mapped[str | None] = mapped_column(String(32), nullable=True)
    suppressed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AlertLog(Base):
    __tablename__ = "alert_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    incident_code: Mapped[str] = mapped_column(String(64), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    zone_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # SENT | SUPPRESSED
    suppression_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)
    suppressed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
