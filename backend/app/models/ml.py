"""SQLAlchemy model for persisted ML feature & inference records."""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import PortableJSONB


def utcnow() -> datetime:
    return datetime.now(UTC)


class MLPrediction(Base):
    __tablename__ = "ml_predictions"
    __table_args__ = (Index("ix_ml_predictions_incident_created", "incident_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    cluster_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    schema_version: Mapped[str] = mapped_column(
        String(64), nullable=False, default="cluster-close-v1"
    )
    model_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    inference_status: Mapped[str] = mapped_column(String(32), nullable=False, default="not_trained")
    predicted_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    probabilities: Mapped[dict | None] = mapped_column(PortableJSONB, nullable=True)
    prototype_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    prototype_components: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)
    feature_vector: Mapped[dict] = mapped_column(PortableJSONB, nullable=False, default=dict)
    missing_fields: Mapped[list] = mapped_column(PortableJSONB, nullable=False, default=list)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
