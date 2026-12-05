"""Features available at the last member acquisition. Distances use the clustering sphere."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import asin, cos, dist, hypot, isfinite, radians, sin, sqrt
from statistics import fmean, median, pstdev

from pydantic import BaseModel, ConfigDict

from app.ml.spherical import EARTH_M, Sample, center, extent

SCHEMA_VERSION = "cluster-close-v1"


@dataclass(frozen=True)
class Member(Sample):
    confidence_numeric: float | None = None
    confidence_label: str | None = None
    daynight: str | None = None
    satellite: str | None = None


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class Thermal(Fields):
    detection_count: int
    unique_observation_times: int
    duration_hours: float
    frp_count: int
    mean_frp_mw: float | None
    median_frp_mw: float | None
    max_frp_mw: float | None
    std_frp_mw: float | None
    numeric_confidence_count: int
    mean_numeric_confidence: float | None
    categorical_confidence_count: int
    confidence_low_fraction: float | None
    confidence_nominal_fraction: float | None
    confidence_high_fraction: float | None
    daynight_count: int
    day_fraction: float | None
    night_fraction: float | None
    satellite_known_count: int
    satellite_count: int | None
    centroid_lon: float
    centroid_lat: float
    bbox_width_km: float
    bbox_height_km: float
    extent_diagonal_km: float
    detections_per_bbox_km2: float | None
    mean_distance_to_centroid_km: float
    median_gap_minutes: float | None
    max_gap_minutes: float | None
    observed_utc_days: int
    gaps_at_least_30_minutes: int | None
    change_in_count: int | None
    change_in_mean_frp_mw: float | None
    change_in_extent_km: float | None
    later_outside_earlier_bbox_fraction: float | None


class EnvironmentFeatures(Fields):
    wind_speed_kmh: float | None = None
    wind_bearing_deg: float | None = None
    wind_age_hours: float | None = None
    wind_distance_km: float | None = None
    terrain_slope_deg: float | None = None
    fuel_dryness_index: float | None = None


class Geography(Fields):
    intersects_protected_zone: bool | None = None
    intersected_zone_count: int | None = None
    nearest_zone_km: float | None = None
    land_cover_class: str | None = None
    vegetation_fraction: float | None = None
    nearest_industrial_site_km: float | None = None
    nearest_settlement_km: float | None = None
    nearest_road_km: float | None = None
    nearest_water_km: float | None = None


def distance_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    a = sin(radians(lat2 - lat1) / 2) ** 2 + (
        cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_M / 1000 * asin(sqrt(min(1, max(0, a))))


def dimensions(box: tuple[float, float, float, float]) -> tuple[float, float]:
    west, south, east, north = box
    km_per_rad = EARTH_M / 1000
    width = km_per_rad * radians((east - west) % 360) * cos(radians((north + south) / 2))
    height = km_per_rad * radians(north - south)
    return width, height


def power(points: list[Member]) -> list[float]:
    return [p.frp for p in points if p.frp is not None and isfinite(p.frp) and p.frp >= 0]


def changes(points: list[Member], start, end):
    middle = start + (end - start) / 2
    early = [p for p in points if p.utc < middle]
    late = [p for p in points if p.utc >= middle]
    if min(len({p.utc for p in half}) for half in (early, late)) < 2:
        return None, None, None, None
    box = extent(early)
    west, south, east, north = box
    inside = sum(
        south <= p.lat <= north and (p.lon - west) % 360 <= (east - west) % 360 for p in late
    )
    early_frp, late_frp = power(early), power(late)
    return (
        len(late) - len(early),
        fmean(late_frp) - fmean(early_frp) if early_frp and late_frp else None,
        hypot(*dimensions(extent(late))) - hypot(*dimensions(box)),
        (len(late) - inside) / len(late),
    )


def extract_thermal(members: list[Member]) -> Thermal:
    if not members or any(p.problem() for p in members):
        raise ValueError("A candidate needs valid, timezone-aware member observations")
    if len({p.detection_id for p in members}) != len(members):
        raise ValueError("Duplicate source detection in candidate")
    points = sorted(members, key=lambda p: (p.utc, p.detection_id))
    times = sorted({p.utc for p in points})
    gaps = [(b - a).total_seconds() / 60 for a, b in zip(times, times[1:], strict=False)]
    counts, frp_change, extent_change, outside = changes(points, times[0], times[-1])
    frp = power(points)
    confidence = [p.confidence_numeric for p in points if p.confidence_numeric is not None]
    labels = Counter(p.confidence_label for p in points if p.confidence_label)
    daynight = Counter(p.daynight for p in points if p.daynight)
    satellites = [p.satellite for p in points if p.satellite]
    lon, lat = center(points)
    width, height = dimensions(extent(points))
    area = width * height

    def fraction(counter, key):
        return counter[key] / counter.total() if counter else None

    return Thermal(
        detection_count=len(points),
        unique_observation_times=len(times),
        duration_hours=(times[-1] - times[0]).total_seconds() / 3600,
        frp_count=len(frp),
        mean_frp_mw=fmean(frp) if frp else None,
        median_frp_mw=median(frp) if frp else None,
        max_frp_mw=max(frp, default=None),
        std_frp_mw=pstdev(frp) if len(frp) >= 2 else None,
        numeric_confidence_count=len(confidence),
        mean_numeric_confidence=fmean(confidence) if confidence else None,
        categorical_confidence_count=labels.total(),
        confidence_low_fraction=fraction(labels, "low"),
        confidence_nominal_fraction=fraction(labels, "nominal"),
        confidence_high_fraction=fraction(labels, "high"),
        daynight_count=daynight.total(),
        day_fraction=fraction(daynight, "D"),
        night_fraction=fraction(daynight, "N"),
        satellite_known_count=len(satellites),
        satellite_count=len(set(satellites)) or None,
        centroid_lon=lon,
        centroid_lat=lat,
        bbox_width_km=width,
        bbox_height_km=height,
        extent_diagonal_km=hypot(width, height),
        detections_per_bbox_km2=len(points) / area if area > 0 else None,
        mean_distance_to_centroid_km=fmean(distance_km(lon, lat, p.lon, p.lat) for p in points),
        median_gap_minutes=median(gaps) if gaps else None,
        max_gap_minutes=max(gaps, default=None),
        observed_utc_days=len({t.date() for t in times}),
        gaps_at_least_30_minutes=sum(g >= 30 for g in gaps) if gaps else None,
        change_in_count=counts,
        change_in_mean_frp_mw=frp_change,
        change_in_extent_km=extent_change,
        later_outside_earlier_bbox_fraction=outside,
    )


def observed_span_km(members: list[Member]) -> float:
    """Two farthest-point sweeps give a lower bound on observed diameter."""
    vectors = [p.vector() for p in members]
    first = vectors[0]
    far = max(vectors, key=lambda v: dist(v, first))
    chord = max(dist(v, far) for v in vectors)
    return 2 * EARTH_M / 1000 * asin(min(1, chord / 2))
