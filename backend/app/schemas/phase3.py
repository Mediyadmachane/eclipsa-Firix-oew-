from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class SpreadHorizonOut(BaseModel):
    horizon_hours: float
    reference_time: datetime
    grid_id: str | None = None
    wind_speed_kmh: float
    wind_bearing_deg: float
    downwind_bearing_deg: float
    terrain_slope_deg: float
    fuel_dryness_index: float
    spread_rate_kmh: float
    length_to_breadth: float
    head_distance_km: float
    backing_distance_km: float
    area_km2: float
    boundary_status: str
    geometry: dict[str, Any]


class SpreadResponse(BaseModel):
    incident_id: int
    incident_code: str
    bearing_convention: str
    model_disclaimer: str
    horizons: list[SpreadHorizonOut]


class ThreatOut(BaseModel):
    zone_id: str
    zone_name: str
    priority: str
    priority_rank: int
    intersects_now: bool
    intersects_1h: bool
    intersects_3h: bool
    intersects_6h: bool
    distance_km: float
    eti_hours: float | None = None
    downwind_bearing_deg: float
    spread_rate_kmh: float
    is_at_risk: bool


class ThreatsResponse(BaseModel):
    incident_id: int
    incident_code: str
    threats: list[ThreatOut]
