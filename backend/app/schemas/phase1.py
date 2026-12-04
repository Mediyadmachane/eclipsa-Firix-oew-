from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    database: str
    postgis_enabled: bool
    dataset_zip_present: bool
    counts: dict[str, int] = Field(default_factory=dict)


class PaginatedResponse(BaseModel):
    total: int
    limit: int
    offset: int


class ThermalDetectionOut(BaseModel):
    id: int
    detection_id: str
    source: str
    latitude: float
    longitude: float
    acq_time: datetime
    frp_mw: float | None = None
    confidence_raw: str | None = None
    confidence_level: str | None = None
    confidence_pct: float | None = None
    satellite: str | None = None
    daynight: str | None = None
    is_partial: bool
    classification: str | None = None
    classification_score: float | None = None
    classification_reasons: list[str] | None = None
    incident_id: int | None = None


class ThermalDetectionListResponse(PaginatedResponse):
    items: list[ThermalDetectionOut]


class EonetEventOut(BaseModel):
    id: int
    event_id: str
    title: str
    category: str
    event_date: datetime | None = None
    geometry_type: str
    boundary_status: str
    geometry: dict[str, Any]


class EonetEventListResponse(PaginatedResponse):
    items: list[EonetEventOut]


class WindTerrainOut(BaseModel):
    id: int
    grid_id: str
    latitude: float
    longitude: float
    timestamp: datetime
    wind_speed_kmh: float
    wind_bearing_deg: float
    terrain_slope_deg: float
    fuel_dryness_index: float
    is_override: bool


class WindTerrainListResponse(PaginatedResponse):
    items: list[WindTerrainOut]


class GeofenceOut(BaseModel):
    id: int
    zone_id: str
    name: str
    category: str
    priority: str
    priority_rank: int
    geometry: dict[str, Any]


class UavDepotOut(BaseModel):
    id: int
    depot_id: str
    name: str
    latitude: float
    longitude: float
    uav_model: str
    max_battery_min: float
    cruise_airspeed_kmh: float
    sensor_swath_m: float
    max_safe_wind_kmh: float
    mandatory_rtb_reserve_pct: float


class ImportBatchOut(BaseModel):
    id: int
    source_archive: str
    file_name: str
    file_hash: str
    status: str
    total_rows: int
    valid_rows: int
    partial_rows: int
    duplicate_rows: int
    rejected_rows: int
    rejection_reasons: dict[str, int]
    created_at: datetime


class QuarantinedRecordOut(BaseModel):
    id: int
    batch_id: int
    source_file: str
    row_number: int | None = None
    natural_key: str | None = None
    reason: str
    raw_payload: dict[str, Any]
    created_at: datetime


class ImportReportResponse(BaseModel):
    batches: list[ImportBatchOut]
    quarantined_sample: list[QuarantinedRecordOut]
    total_quarantined: int
