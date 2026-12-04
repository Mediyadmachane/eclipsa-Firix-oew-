from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.phase5 import DecisionLogOut


class SyntheticDetectionIn(BaseModel):
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    frp_mw: float = Field(default=60.0, ge=0.0)
    confidence: str = "high"
    satellite: str = "SYNTH_SIM"
    acq_time: datetime | None = None


class WindOverrideIn(BaseModel):
    grid_id: str | None = None
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    wind_speed_kmh: float = Field(ge=0.0, le=200.0)
    wind_bearing_deg: float = Field(ge=0.0, le=360.0)
    terrain_slope_deg: float | None = Field(default=None, ge=0.0, le=90.0)
    fuel_dryness_index: float | None = Field(default=None, ge=0.0, le=2.0)


class DepotLimitUpdateIn(BaseModel):
    depot_id: str
    max_battery_min: float | None = Field(default=None, gt=1.0, le=600.0)
    max_safe_wind_kmh: float | None = Field(default=None, gt=0.0, le=150.0)
    mandatory_rtb_reserve_pct: float | None = Field(default=None, ge=0.0, le=90.0)
    cruise_airspeed_kmh: float | None = Field(default=None, gt=5.0, le=300.0)


class EventInjectionRequest(BaseModel):
    synthetic_detections: list[SyntheticDetectionIn] | None = None
    wind_override: WindOverrideIn | None = None
    depot_update: DepotLimitUpdateIn | None = None
    event_time: datetime | None = None


class EventInjectionResponse(BaseModel):
    trigger: str
    event_time: datetime
    incidents_recomputed: int
    alerts_sent: int
    alerts_suppressed: int
    decisions: list[DecisionLogOut]
