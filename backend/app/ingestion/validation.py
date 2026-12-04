import math
import re
from datetime import UTC, datetime

from shapely.geometry import Point, Polygon


class Invalid(ValueError):
    pass


def string(value, key):
    if not isinstance(value, str) or not value.strip():
        raise Invalid(f"{key}: required text")
    return value.strip()


def number(value, key, low=None, high=None):
    try:
        if isinstance(value, bool):
            raise ValueError
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        raise Invalid(f"{key}: expected number") from None
    if (
        not math.isfinite(n)
        or (low is not None and n < low)
        or (high is not None and n > high)
    ):
        raise Invalid(f"{key}: nonfinite or outside allowed range")
    return n


def timestamp(value):
    s = str(value).strip()
    try:
        if re.fullmatch(r"[+-]?\d+(\.\d+)?", s):
            return datetime.fromtimestamp(float(s), UTC)
        if "/" in s:
            dt = datetime.strptime(s, "%Y/%m/%d %H:%M:%S")
        else:
            dt = datetime.fromisoformat(s)
        return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).astimezone(UTC)
    except (ValueError, OverflowError, OSError):
        raise Invalid(
            "invalid timestamp (expected ISO, year-first slash time or epoch seconds)"
        ) from None


def pair(p):
    if not isinstance(p, (tuple, list)) or len(p) != 2:
        raise Invalid("expected two coordinates")
    return number(p[0], "longitude", -180, 180), number(p[1], "latitude", -90, 90)


def bbox(value):
    try:
        w, s, e, n = value.split(",")
        w, s = pair([w, s])
        e, n = pair([e, n])
        if w >= e or s >= n:
            raise ValueError
        return w, s, e, n
    except ValueError:
        raise Invalid(
            "bbox requires west,south,east,north in increasing order"
        ) from None


def geometry(kind, coords, *, lat_first=False):
    if kind == "Point":
        return Point(pair(coords))
    if kind != "Polygon" or not isinstance(coords, list) or not coords:
        raise Invalid("expected Point or nonempty Polygon")
    rings = []
    for ring in coords:
        if not isinstance(ring, list) or len(ring) < 4:
            raise Invalid("short polygon ring")
        points = []
        for p in ring:
            if lat_first and isinstance(p, list):
                p = p[::-1]
            points.append(pair(p))
        if points[0] != points[-1]:
            raise Invalid("unclosed polygon ring")
        rings.append(points)
    poly = Polygon(rings[0], rings[1:])
    if not poly.is_valid or poly.is_empty:
        raise Invalid("invalid polygon topology")
    return poly


def confidence(value):
    s = str(value).strip().lower()
    labels = {
        "l": "low",
        "n": "nominal",
        "h": "high",
        "low": "low",
        "nominal": "nominal",
        "high": "high",
    }
    if s in labels:
        return None, labels[s]
    return number(value, "confidence", 0, 100), None
