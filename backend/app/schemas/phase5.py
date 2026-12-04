from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class MissionPlanRequest(BaseModel):
    incident_id: int
    depot_id: str | int
    at_time: datetime | None = None


class WaypointOut(BaseModel):
    seq: int
    lat: float
    lon: float
    phase: str
    distance_from_prev_km: float
    leg_ground_speed_kmh: float
    crab_angle_deg: float
    headwind_kmh: float
    crosswind_kmh: float
    battery_at_arrival_pct: float
    rtb_required_pct: float


class MissionPlanPreview(BaseModel):
    incident_id: int
    depot_id: str
    feasible: bool
    feasibility_status: str
    coverage_type: str
    reasons: list[str]
    planned_distance_km: float
    planned_duration_min: float
    estimated_battery_used_pct: float
    planned_coverage_pct: float
    wind_speed_kmh: float
    downwind_bearing_deg: float
    waypoints: list[WaypointOut]
    simulation_disclaimer: str = "UAV operations and telemetry are SIMULATED only."


class UavMissionOut(BaseModel):
    id: int
    mission_code: str
    incident_id: int
    depot_id: int
    depot_code: str
    status: str
    feasibility_status: str
    coverage_type: str
    reasons: list[str]
    waypoints: list[WaypointOut]
    planned_distance_km: float
    planned_duration_min: float
    estimated_battery_used_pct: float
    planned_coverage_pct: float
    current_lat: float
    current_lon: float
    current_heading_deg: float
    current_ground_speed_kmh: float
    current_battery_pct: float
    current_waypoint_idx: int
    current_phase: str
    achieved_coverage_pct: float
    wind_speed_kmh: float
    downwind_bearing_deg: float
    headwind_kmh: float
    crosswind_kmh: float
    trail: list[list[float]]
    created_at: datetime
    updated_at: datetime
    simulation_disclaimer: str = "UAV operations and telemetry are SIMULATED only."


class TelemetryTickRequest(BaseModel):
    sim_seconds: float = Field(default=60.0, gt=0, le=3600)


class DecisionLogOut(BaseModel):
    id: int
    mission_id: int | None = None
    incident_id: int | None = None
    decision: str
    reason: str
    details: dict[str, Any]
    created_at: datetime
