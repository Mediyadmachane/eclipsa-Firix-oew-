from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class LifecycleUpdateRequest(BaseModel):
    lifecycle_state: Literal[
        "DETECTED",
        "UNDER_VERIFICATION",
        "CONFIRMED",
        "TEAM_ASSIGNED",
        "EN_ROUTE",
        "ON_SCENE",
        "CONTAINED",
        "CLOSED",
        "FALSE_ALARM",
    ]
    note: str | None = None


class CitizenReportRequest(BaseModel):
    confirms_fire: bool
    note: str | None = None
    reporter_lat: float | None = None
    reporter_lon: float | None = None


class CitizenReportOut(BaseModel):
    id: int
    incident_id: int
    confirms_fire: bool
    note: str | None = None
    citizen_yes_count: int
    citizen_no_count: int
    lifecycle_state: str
    created_at: datetime


class EmergencyTeamOut(BaseModel):
    id: int
    team_code: str
    name: str
    station_lat: float
    station_lon: float
    current_lat: float
    current_lon: float
    status: str
    needs_support: bool
    assigned_incident_id: int | None = None
    assigned_incident_code: str | None = None
    eta_min: float | None = None
    route_coords: list[list[float]] | None = None
    route_distance_km: float | None = None
    route_steps: list[dict] | None = None
    route_source: str | None = None
    updated_at: datetime


class TeamRouteOut(BaseModel):
    team_id: int
    team_code: str
    incident_id: int
    incident_code: str
    coordinates: list[list[float]]
    distance_km: float
    duration_min: float
    steps: list[dict]
    source: str


class TeamDispatchRequest(BaseModel):
    incident_id: int


class TeamStatusRequest(BaseModel):
    status: Literal["AVAILABLE", "EN_ROUTE", "ON_SCENE", "CONTAINED", "RETURNING"]
    needs_support: bool | None = None
    current_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    current_lon: float | None = Field(default=None, ge=-180.0, le=180.0)


class DashboardSummaryOut(BaseModel):
    active_incidents: int
    confirmed_incidents: int
    false_alarm_incidents: int
    threatened_zones: int
    available_drones: int
    active_drones: int
    available_teams: int
    deployed_teams: int
    unacknowledged_critical_alerts: int
    total_suppressed_duplicates: int
