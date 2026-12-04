from datetime import datetime
from typing import Literal
from uuid import UUID

from geoalchemy2.shape import to_shape
from pydantic import BaseModel, ConfigDict, Field, field_validator
from shapely.geometry import mapping


class DTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    limit: int
    offset: int
    total: int


class Summary(DTO):
    reasons: dict[str, int] = Field(default_factory=dict)
    failure: str | None = None
    rolled_back_records: int = 0


class RunOut(DTO):
    run_id: UUID
    source_name: str
    source_type: str
    source_file: str
    started_at: datetime
    completed_at: datetime | None
    status: str
    total_records: int
    accepted_records: int
    rejected_records: int
    duplicate_records: int
    warning_count: int
    error_count: int
    summary: Summary


class Point(DTO):
    type: Literal["Point"]
    coordinates: tuple[float, float]


class Polygon(DTO):
    type: Literal["Polygon"]
    coordinates: list[list[tuple[float, float]]]


class Located(DTO):
    raw_id: UUID
    geometry: Point | Polygon = Field(validation_alias="geom")

    @field_validator("geometry", mode="before")
    @classmethod
    def geo(cls, v):
        return mapping(to_shape(v))


class Station(Located):
    source: str
    geometry: Point = Field(validation_alias="geom")


class DetectionOut(Station):
    detection_id: str
    acq_time: datetime
    frp_mw: float | None
    confidence_numeric: float | None
    confidence_label: str | None
    satellite: str | None
    daynight: str | None


class ObservationOut(Located):
    observed_at: datetime


class Category(DTO):
    id: str
    title: str


class EventOut(DTO):
    raw_id: UUID
    source: str
    event_id: str
    title: str
    categories: list[Category]
    observations: list[ObservationOut]


class EnvironmentOut(Station):
    grid_id: str
    timestamp: datetime
    wind_speed_kmh: float
    wind_bearing_deg: float
    terrain_slope_deg: float
    fuel_dryness_index: float


class ZoneOut(Located):
    source: str
    geometry: Polygon = Field(validation_alias="geom")
    zone_id: str
    name: str
    category: str
    priority: str


class DepotOut(Station):
    depot_id: str
    name: str
    uav_model: str
    max_battery_min: float
    cruise_airspeed_kmh: float
    sensor_swath_m: float
    max_safe_wind_kmh: float
    mandatory_rtb_reserve_pct: float


class IndustrialHeatSourceOut(Station):
    """Public reference-source shape; independent of the SQLAlchemy model."""

    source_id: str
    name: str
    source_type: str
    country: str
    active_years: list[int]
    annual_data: dict[str, list[dict[str, str | float | None]]]
    source_url: str
    release: str
    attribution: str
