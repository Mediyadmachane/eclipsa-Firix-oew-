"""Detection validation & normalization helpers for standalone ML pipelines."""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime


class Invalid(ValueError):
    pass


def string(value, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise Invalid(f"{key}: required text")
    return value.strip()


def number(value, key: str, low: float | None = None, high: float | None = None) -> float:
    try:
        if isinstance(value, bool):
            raise ValueError
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        raise Invalid(f"{key}: expected number") from None
    if not math.isfinite(n) or (low is not None and n < low) or (high is not None and n > high):
        raise Invalid(f"{key}: nonfinite or outside allowed range")
    return n


def timestamp(value) -> datetime:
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


def confidence(value) -> tuple[float | None, str | None]:
    if value is None:
        raise Invalid("confidence: missing")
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


def detection(r: dict, w: list[str] | None = None) -> dict:
    """Normalize a raw satellite detection dict for ML Member conversion."""
    warnings = w if w is not None else []
    problems = []
    lat = None
    lon = None
    try:
        lat = number(r.get("latitude"), "latitude", -90, 90)
    except Invalid as exc:
        problems.append(str(exc))
    try:
        lon = number(r.get("longitude"), "longitude", -180, 180)
    except Invalid as exc:
        problems.append(str(exc))
    try:
        acquired = timestamp(r.get("acq_time"))
    except Invalid as exc:
        problems.append(str(exc))
        acquired = datetime.now(UTC)
    if problems:
        raise Invalid(" / ".join(problems))

    result = dict(
        detection_id=string(r.get("detection_id"), "detection_id"),
        latitude=lat,
        longitude=lon,
        acq_time=acquired,
    )
    try:
        result["frp_mw"] = number(r.get("frp_mw", r.get("frp")), "frp_mw", 0)
    except Invalid as e:
        warnings.append(str(e))
        result["frp_mw"] = None
    try:
        a, b = confidence(r.get("confidence"))
    except Invalid as e:
        warnings.append(str(e))
        a = b = None
    sat = r.get("satellite")
    if not isinstance(sat, str) or sat.strip().upper() in {"", "UNKNOWN"}:
        sat = None
        warnings.append("satellite: missing or unknown")
    day = str(r.get("daynight", "")).strip().upper()
    if day not in ("D", "N"):
        day = None
        warnings.append("daynight: missing or invalid")
    return dict(
        **result,
        confidence_numeric=a,
        confidence_label=b,
        satellite=sat.strip() if sat else None,
        daynight=day,
    )
