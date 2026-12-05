"""Pydantic schemas for OEW ML feature extraction, prediction, audit, and live alerts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.ml.features import SCHEMA_VERSION, EnvironmentFeatures, Geography, Thermal


class MLStatusOut(BaseModel):
    initialized: bool
    model_loaded: bool
    model_path: str | None = None
    model_version: str | None = None
    model_classes: list[str] = Field(default_factory=list)
    model_stages: list[str] = Field(default_factory=list)
    model_error: str | None = None
    reference_count: int = 0
    reference_version: str | None = None
    live_state_path: str
    live_alerts_count: int = 0
    schema_version: str = SCHEMA_VERSION


class MLClassificationOut(BaseModel):
    status: Literal["not_trained", "model_output"] = "not_trained"
    label: str | None = None
    probabilities: dict[str, float] | None = None
    model_version: str | None = None


class MLIncidentFeaturesOut(BaseModel):
    incident_id: int
    incident_code: str
    schema_version: str = SCHEMA_VERSION
    thermal: Thermal
    environment: EnvironmentFeatures
    geography: Geography
    missing_fields: list[str]
    grid_reference: dict | None = None
    classification: MLClassificationOut
    prototype: dict
    eonet_matches: list[dict]


class MLMemberInput(BaseModel):
    detection_id: str = Field(min_length=1)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    acq_time: str
    frp_mw: float | None = Field(default=None, ge=0.0)
    confidence: str | float | int | None = None
    daynight: str | None = None
    satellite: str | None = None


class MLPredictRequest(BaseModel):
    incident_id: int | None = None
    members: list[MLMemberInput] | None = None
    stage: Literal["provisional", "closed"] = "closed"
    persist: bool = True


class MLPredictResponse(BaseModel):
    prediction_id: int | None = None
    incident_id: int | None = None
    cluster_key: str
    schema_version: str = SCHEMA_VERSION
    stage: str
    classification: MLClassificationOut
    prototype: dict
    missing_fields: list[str]
    latency_ms: float


class MLPredictionLogOut(BaseModel):
    id: int
    incident_id: int | None = None
    cluster_key: str
    schema_version: str
    model_version: str | None = None
    inference_status: str
    predicted_label: str | None = None
    probabilities: dict[str, float] | None = None
    prototype_score: float
    prototype_components: dict
    missing_fields: list[str]
    latency_ms: float | None = None
    created_at: datetime


class MLAuditRequest(BaseModel):
    incident_ids: list[int] | None = None
    publish: bool = False


class MLAuditResponse(BaseModel):
    readiness: dict
    clusters_audited: int
    matches_count: int
    published_dir: str | None = None


class LiveIngestRequest(BaseModel):
    members: list[MLMemberInput] = Field(default_factory=list)
    advance_to: datetime | None = None


class LiveIncidentProjection(BaseModel):
    incident_id: str
    source: str = "live.satellite"
    cluster_id: str
    status: str
    center: tuple[float, float]
    bbox: list[float]
    first_at: str
    last_at: str
    detection_count: int
    classification: MLClassificationOut
    thermal: Thermal
    environment: EnvironmentFeatures
    geography: Geography
    prototype: dict


class LiveAlertOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    seq: int
    incident: LiveIncidentProjection | None = None


class LiveAlertsOut(BaseModel):
    items: list[LiveAlertOut]
    next_cursor: int


class LiveIngestResponse(BaseModel):
    timing: dict
    emitted_count: int
    next_cursor: int
    items: list[LiveAlertOut]
