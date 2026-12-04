"""Public candidate summaries and run metadata."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from app.schemas import DTO, Point

from .algorithm import Parameters


class Distribution(DTO):
    min: float | None
    median: float | None
    max: float | None
    bins: dict[str, int]


class Statistics(DTO):
    input_count: int
    clustered_count: int
    core_count: int
    border_count: int
    noise_count: int
    skipped_count: int
    skip_reasons: dict[str, int]
    cluster_count: int
    sizes: Distribution
    duration_minutes: Distribution


class RunInfo(DTO):
    run_id: UUID
    source: str
    algorithm: str
    parameters: Parameters
    created_at: datetime


class RunOut(RunInfo):
    summary: Statistics


class CandidateOut(DTO):
    kind: Literal["candidate_thermal_cluster"] = "candidate_thermal_cluster"
    cluster_id: UUID
    run: RunInfo
    detection_count: int
    center: Point
    bbox: tuple[float, float, float, float]
    first_at: datetime
    last_at: datetime
    duration_seconds: float
    frp_count: int
    mean_frp_mw: float | None
    max_frp_mw: float | None


class Member(DTO):
    detection_id: str
    role: Literal["core", "border"]


class Detail(CandidateOut):
    members: list[Member]
