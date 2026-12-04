from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class HeatSourceOut(BaseModel):
    id: int
    source_key: str
    centroid_lat: float
    centroid_lon: float
    detection_count: int
    distinct_days: int
    distinct_passes: int
    mean_frp_mw: float | None = None
    frp_cv: float | None = None
    first_seen: datetime
    last_seen: datetime
    reasons: list[str]
    geometry: dict[str, Any]


class IncidentSnapshotOut(BaseModel):
    id: int
    window_start: datetime
    window_end: datetime
    centroid_lat: float
    centroid_lon: float
    area_km2: float
    detection_count: int
    total_frp_mw: float
    max_frp_mw: float
    area_delta_pct: float | None = None
    centroid_drift_km: float | None = None
    frp_delta_pct: float | None = None
    trend: str
    geometry: dict[str, Any]


class IncidentOut(BaseModel):
    id: int
    incident_code: str
    name: str
    status: str
    severity: str
    boundary_status: str
    centroid_lat: float
    centroid_lon: float
    area_km2: float
    detection_count: int
    total_frp_mw: float
    max_frp_mw: float
    first_seen: datetime
    last_seen: datetime
    eonet_event_id: str | None = None
    eonet_match_distance_km: float | None = None
    eonet_boundary_status: str | None = None
    lifecycle_state: str = "DETECTED"
    evidence_breakdown: dict[str, Any] = {}
    citizen_yes_count: int = 0
    citizen_no_count: int = 0
    geometry: dict[str, Any]


class DetectPipelineResult(BaseModel):
    total_detections: int
    stationary: int
    noise: int
    wildfire_candidates: int
    heat_sources_found: int
    incidents_found: int
