"""Deterministic DBSCAN with independent spherical distance and UTC time limits."""

import json
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import product
from math import atan2, cos, degrees, dist, floor, fsum, hypot, isfinite, radians, sin
from statistics import fmean
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field

EARTH_M = 6_371_008.8
VERSION = "spherical-dbscan-v1"
type Vector = tuple[float, float, float]
type Role = Literal["core", "border", "noise", "skipped"]


class Parameters(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False, extra="forbid")
    radius_m: float = Field(1500.0, ge=1, le=1_000_000)
    window_minutes: int = Field(60, ge=1, le=10080)
    min_samples: int = Field(5, ge=2, le=100000)


@dataclass(frozen=True)
class Sample:
    key: int
    detection_id: str
    lon: float | None
    lat: float | None
    time: datetime
    frp: float | None = None

    def problem(self) -> str | None:
        if (
            self.lon is None
            or self.lat is None
            or not (-180 <= self.lon <= 180 and -90 <= self.lat <= 90)
        ):
            return "invalid coordinates"
        if self.time.utcoffset() is None:
            return "timezone required"
        return None

    @property
    def utc(self) -> datetime:
        return self.time.astimezone(UTC)

    def vector(self) -> Vector:
        assert self.lon is not None and self.lat is not None
        lon, lat = radians(self.lon), radians(self.lat)
        return cos(lat) * cos(lon), cos(lat) * sin(lon), sin(lat)


@dataclass(frozen=True)
class Assignment:
    group: int | None
    role: Role
    reason: str | None = None


class Neighborhood:
    """Bucket unit vectors and times. Adjacent cells bound the search, then both exact tests apply.

    A spherical arc of length r has chord 2 sin(r / (2 R)) on the unit sphere.
    This is equivalent to a great-circle threshold and has no longitude seam.
    """

    def __init__(self, points: list[Sample], params: Parameters) -> None:
        self.window = timedelta(minutes=params.window_minutes)
        # Allow about six nanometres for roundoff at an inclusive boundary.
        # Use the same width for indexing so a boundary pair cannot be missed.
        self.chord = 2 * sin(params.radius_m / (2 * EARTH_M)) + 1e-15
        self.xyz = [p.vector() for p in points]
        self.times = [p.utc for p in points]
        self.cells: list[tuple[int, int, int, int]] = []
        self.index: dict[tuple[int, int, int, int], list[int]] = defaultdict(list)
        epoch = datetime(1970, 1, 1, tzinfo=UTC)
        for i, (x, y, z) in enumerate(self.xyz):
            cell = (
                floor(x / self.chord),
                floor(y / self.chord),
                floor(z / self.chord),
                (self.times[i] - epoch) // self.window,
            )
            self.cells.append(cell)
            self.index[cell].append(i)

    def neighbors(self, i: int) -> list[int]:
        x, y, z, t = self.cells[i]
        result = []
        for a, b, c, d in product((-1, 0, 1), repeat=4):
            for j in self.index.get((x + a, y + b, z + c, t + d), ()):
                if (
                    abs(self.times[i] - self.times[j]) <= self.window
                    and dist(self.xyz[i], self.xyz[j]) <= self.chord
                ):
                    result.append(j)
        return result


def cluster(samples: list[Sample], params: Parameters) -> dict[int, Assignment]:
    """Visit each point once. Only cores expand. Earlier noise can become border.

    Sort by source-local detection ID so the first core component wins shared borders.
    The query point counts toward min_samples.
    """
    result: dict[int, Assignment] = {}
    points = []
    for p in sorted(samples, key=lambda p: p.detection_id):
        if reason := p.problem():
            result[p.key] = Assignment(None, "skipped", reason)
        else:
            points.append(p)
    index = Neighborhood(points, params)
    group = 0
    for i, p in enumerate(points):
        if p.key in result:
            continue
        neighbors = index.neighbors(i)
        if len(neighbors) < params.min_samples:
            result[p.key] = Assignment(None, "noise")
            continue
        group += 1
        result[p.key] = Assignment(group, "core")
        queue = deque(neighbors)
        queued = set(neighbors)
        while queue:
            j = queue.popleft()
            key = points[j].key
            previous = result.get(key)
            if previous:
                if previous.role == "noise":
                    result[key] = Assignment(group, "border")
                continue
            nearby = index.neighbors(j)
            if len(nearby) < params.min_samples:
                result[key] = Assignment(group, "border")
                continue
            result[key] = Assignment(group, "core")
            for k in nearby:
                if k not in queued:
                    queued.add(k)
                    queue.append(k)
    return result


def identity(source: str, members: list[Sample]) -> UUID:
    """Stable across databases and reruns while the source and member IDs stay equal."""
    return uuid5(
        NAMESPACE_URL,
        json.dumps(["earthwatch", source, sorted(p.detection_id for p in members)]),
    )


def extent(points: list[Sample]) -> tuple[float, float, float, float]:
    """Remove the largest empty longitude gap. West > east crosses the antimeridian."""
    lons = sorted(p.lon for p in points if p.lon is not None)
    lats = [p.lat for p in points if p.lat is not None]
    gaps = [b - a for a, b in zip(lons, lons[1:] + [lons[0] + 360])]
    i = gaps.index(max(gaps))
    return lons[(i + 1) % len(lons)], min(lats), lons[i], max(lats)


def center(points: list[Sample]) -> tuple[float, float]:
    """Spherical mean, with a deterministic representative for a cancelling vector."""
    x, y, z = (fsum(axis) for axis in zip(*(p.vector() for p in points)))
    if hypot(x, y, z) < 1e-12 * len(points):
        return center([min(points, key=lambda p: p.detection_id)])
    return degrees(atan2(y, x)), degrees(atan2(z, hypot(x, y)))


def summarize(points: list[Sample]) -> dict:
    """Describe observed samples only. Missing FRP contributes neither zero nor weight."""
    power = [p.frp for p in points if p.frp is not None and isfinite(p.frp)]
    start = min(p.utc for p in points)
    end = max(p.utc for p in points)
    return dict(
        detection_count=len(points),
        first_at=start,
        last_at=end,
        duration_seconds=(end - start).total_seconds(),
        bbox=list(extent(points)),
        frp_count=len(power),
        mean_frp_mw=fmean(power) if power else None,
        max_frp_mw=max(power, default=None),
    )
