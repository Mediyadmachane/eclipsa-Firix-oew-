from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from shapely.geometry import Polygon, shape
from shapely.geometry.base import BaseGeometry

from app.core.config import Settings, get_settings

_NULL_STRINGS = {"", "na", "n/a", "null", "none", "nan"}
_BAD_TS_STRINGS = {"bad_ts", "invalid", "err", "error"}
_TEXT_CONFIDENCE_MAP = {
    "low": "low",
    "l": "low",
    "nominal": "nominal",
    "n": "nominal",
    "medium": "nominal",
    "med": "nominal",
    "high": "high",
    "h": "high",
}

_TIME_FORMATS = (
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
)


def is_null_value(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    if isinstance(val, str) and val.strip().lower() in _NULL_STRINGS:
        return True
    return False


def parse_timestamp_utc(raw: Any) -> datetime:
    """Parse mixed timestamps (ISO-Z, slash, space, Unix epoch) into UTC-aware datetime."""
    if is_null_value(raw):
        raise ValueError("missing_timestamp")

    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return _epoch_to_utc(float(raw))

    text = str(raw).strip()
    if text.lower() in _BAD_TS_STRINGS:
        raise ValueError("bad_timestamp")

    # Numeric epoch string
    try:
        num = float(text)
        if math.isfinite(num):
            return _epoch_to_utc(num)
    except ValueError:
        pass

    # Try ISO 8601 directly first (handles offsets and trailing Z in Python 3.11+)
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except ValueError:
        pass

    for fmt in _TIME_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt.astimezone(UTC)
        except ValueError:
            continue

    raise ValueError("unparseable_timestamp")


def _epoch_to_utc(epoch: float) -> datetime:
    if not math.isfinite(epoch) or epoch < 0:
        raise ValueError("invalid_epoch_timestamp")
    # Handle milliseconds if > year 3000 in seconds
    if epoch > 1e12:
        epoch = epoch / 1000.0
    try:
        return datetime.fromtimestamp(epoch, tz=UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise ValueError("invalid_epoch_timestamp") from exc


def validate_lat_lon(lat: Any, lon: Any) -> tuple[float, float]:
    """Validate WGS84 latitude/longitude and reject sentinels such as 999 / -999."""
    if is_null_value(lat) or is_null_value(lon):
        raise ValueError("missing_coordinates")
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError) as exc:
        raise ValueError("non_numeric_coordinates") from exc

    if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
        raise ValueError("non_finite_coordinates")
    if lat_f < -90.0 or lat_f > 90.0 or lon_f < -180.0 or lon_f > 180.0:
        raise ValueError("sentinel_or_out_of_range_coords")
    return lat_f, lon_f


def parse_optional_frp(raw: Any) -> float | None:
    """Parse Fire Radiative Power (MW). Reject negative sentinels like -999."""
    if is_null_value(raw):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_frp") from exc
    if not math.isfinite(val):
        raise ValueError("invalid_frp")
    if val < 0.0:
        raise ValueError("sentinel_negative_frp")
    return val


def parse_confidence(
    raw: Any, settings: Settings | None = None
) -> tuple[str | None, str | None, float | None]:
    """Parse mixed numeric (0-100) and text (low/nominal/high) confidence.

    Never invents numeric percentages for categorical text values.
    """
    cfg = settings or get_settings()
    if is_null_value(raw):
        return None, None, None

    raw_str = str(raw).strip()
    lower = raw_str.lower()
    if lower in _TEXT_CONFIDENCE_MAP:
        return raw_str, _TEXT_CONFIDENCE_MAP[lower], None

    try:
        pct = float(raw_str)
    except ValueError as exc:
        raise ValueError("invalid_confidence_value") from exc

    if not math.isfinite(pct) or pct < 0.0 or pct > 100.0:
        raise ValueError("invalid_confidence_range")

    if pct < cfg.CONFIDENCE_LOW_MAX_PCT:
        level = "low"
    elif pct < cfg.CONFIDENCE_NOMINAL_MAX_PCT:
        level = "nominal"
    else:
        level = "high"
    return raw_str, level, pct


def parse_geofence_polygon_latlon(coords: Any) -> Polygon:
    """Convert a [lat, lon] geofence polygon into a valid Shapely Polygon (lon, lat)."""
    if not isinstance(coords, list) or not coords:
        raise ValueError("empty_geofence_polygon")

    # Support either [[lat, lon], ...] or [[[lat, lon], ...]]
    ring = coords[0] if isinstance(coords[0][0], list) else coords
    if len(ring) < 3:
        raise ValueError("insufficient_polygon_vertices")

    lonlat_ring: list[tuple[float, float]] = []
    for pt in ring:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            raise ValueError("invalid_polygon_vertex")
        lat_f, lon_f = validate_lat_lon(pt[0], pt[1])
        lonlat_ring.append((lon_f, lat_f))

    if lonlat_ring[0] != lonlat_ring[-1]:
        lonlat_ring.append(lonlat_ring[0])

    if len(lonlat_ring) < 4:
        raise ValueError("insufficient_closed_polygon_vertices")

    poly = Polygon(lonlat_ring)
    if poly.is_empty or not poly.is_valid or poly.area <= 0:
        raise ValueError("invalid_geofence_geometry")
    return poly


def parse_eonet_geojson_geometry(geom_dict: dict[str, Any]) -> BaseGeometry:
    """Parse GeoJSON geometry ([lon, lat]) and verify coordinates and validity."""
    if not isinstance(geom_dict, dict) or "type" not in geom_dict or "coordinates" not in geom_dict:
        raise ValueError("invalid_geojson_structure")

    _validate_geojson_coords(geom_dict["coordinates"])
    geom = shape(geom_dict)
    if geom.is_empty or not geom.is_valid:
        raise ValueError("invalid_eonet_geometry")
    return geom


def _validate_geojson_coords(coords: Any) -> None:
    if isinstance(coords, (list, tuple)) and coords and isinstance(coords[0], (int, float)):
        if len(coords) < 2:
            raise ValueError("invalid_geojson_point")
        lon_f = float(coords[0])
        lat_f = float(coords[1])
        validate_lat_lon(lat_f, lon_f)
        return
    if isinstance(coords, (list, tuple)):
        for item in coords:
            _validate_geojson_coords(item)
        return
    raise ValueError("invalid_geojson_coordinates")


def normalize_priority(priority: Any) -> tuple[str, int]:
    """Normalize geofence priority to (display_str, rank_int where 1 is highest)."""
    if is_null_value(priority):
        return "MEDIUM", 3
    text = str(priority).strip().upper()
    mapping = {
        "CRITICAL": 1,
        "1": 1,
        "HIGH": 2,
        "2": 2,
        "MEDIUM": 3,
        "MODERATE": 3,
        "3": 3,
        "LOW": 4,
        "4": 4,
    }
    if text in mapping:
        return text, mapping[text]
    try:
        num = int(float(text))
        return text, max(1, min(5, num))
    except ValueError:
        return text, 3
