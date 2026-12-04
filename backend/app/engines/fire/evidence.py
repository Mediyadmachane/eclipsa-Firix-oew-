"""5-criteria composite fire evidence scoring & industrial context analysis."""

from __future__ import annotations

from datetime import UTC, datetime
from math import exp

from app.core.geo import haversine_km
from app.models.fire import HeatSource
from app.models.ingestion import ThermalDetection

# 5-criteria weights aligned with OEW specification (pp. 34-37, 201-205)
_WEIGHT_DISTANCE = 0.25
_WEIGHT_TIME = 0.20
_WEIGHT_FRP = 0.25
_WEIGHT_CONFIDENCE = 0.20
_WEIGHT_HISTORY_PENALTY = 0.10


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(UTC)
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _det_conf_pct(d: ThermalDetection) -> float:
    if d.confidence_pct is not None:
        return float(d.confidence_pct)
    lvl = (d.confidence_level or "").upper()
    if lvl == "HIGH":
        return 90.0
    if lvl == "MEDIUM":
        return 65.0
    if lvl == "LOW":
        return 35.0
    return 60.0


def compute_evidence_breakdown(
    *,
    centroid_lat: float,
    centroid_lon: float,
    detections: list[ThermalDetection] | None = None,
    heat_sources: list[HeatSource] | None = None,
    detection_count: int = 1,
    max_frp_mw: float = 0.0,
    last_seen: datetime | None = None,
    now: datetime | None = None,
    mean_confidence: float | None = None,
) -> dict:
    """Compute a 5-criteria composite evidence breakdown (0..1) and industrial context."""
    ref_now = _ensure_utc(now)
    latest_dt = _ensure_utc(last_seen)

    if detections:
        latest_dt = max(_ensure_utc(d.acq_time) for d in detections)
        max_frp_mw = max(float(d.frp_mw or 0.0) for d in detections)
        confs = [_det_conf_pct(d) / 100.0 for d in detections]
        conf_score = min(1.0, max(0.0, sum(confs) / len(confs)))
        dists = [
            haversine_km(centroid_lat, centroid_lon, d.latitude, d.longitude) for d in detections
        ]
        avg_dist = sum(dists) / len(dists) if dists else 0.0
        distance_score = max(0.2, min(1.0, exp(-avg_dist / 3.5)))
        detection_count = len(detections)
    else:
        conf_score = min(
            1.0, max(0.0, (mean_confidence if mean_confidence is not None else 75.0) / 100.0)
        )
        distance_score = 0.85 if detection_count >= 2 else 0.60

    # Time recency score relative to latest observation or reference clock
    age_hours = max(0.0, (ref_now - latest_dt).total_seconds() / 3600.0)
    time_score = max(0.25, min(1.0, exp(-age_hours / 24.0)))

    # Radiative energy score (FRP normalized against 120 MW reference)
    frp_score = min(1.0, max(0.05, float(max_frp_mw or 0.0) / 120.0))

    # Industrial / stationary heat-source proximity penalty & anomaly classification
    nearest_hs_km: float | None = None
    nearest_hs: HeatSource | None = None
    for hs in heat_sources or []:
        d_km = haversine_km(centroid_lat, centroid_lon, hs.centroid_lat, hs.centroid_lon)
        if nearest_hs_km is None or d_km < nearest_hs_km:
            nearest_hs_km = d_km
            nearest_hs = hs

    industrial_context = "NONE"
    history_penalty = 0.0
    if nearest_hs is not None and nearest_hs_km is not None and nearest_hs_km <= 3.0:
        baseline_frp = max(1.0, float(nearest_hs.mean_frp_mw or 15.0))
        frp_ratio = float(max_frp_mw or 0.0) / baseline_frp
        if frp_ratio >= 2.2 or float(max_frp_mw or 0.0) >= baseline_frp + 45.0:
            industrial_context = "UNUSUAL_HEAT_NEAR_INDUSTRIAL_SITE"
            history_penalty = 0.35
        else:
            industrial_context = "POSSIBLE_NORMAL_INDUSTRIAL_HEAT"
            history_penalty = 0.85
    elif nearest_hs_km is not None and nearest_hs_km <= 6.0:
        history_penalty = 0.20

    composite = (
        _WEIGHT_DISTANCE * distance_score
        + _WEIGHT_TIME * time_score
        + _WEIGHT_FRP * frp_score
        + _WEIGHT_CONFIDENCE * conf_score
        + _WEIGHT_HISTORY_PENALTY * (1.0 - history_penalty)
    )
    composite_score = round(min(1.0, max(0.0, composite)), 3)

    return {
        "distance": round(distance_score, 3),
        "time": round(time_score, 3),
        "frp": round(frp_score, 3),
        "confidence": round(conf_score, 3),
        "history_penalty": round(history_penalty, 3),
        "composite_score": composite_score,
        "industrial_context": industrial_context,
        "nearest_heat_source_km": round(nearest_hs_km, 2) if nearest_hs_km is not None else None,
        "detection_count": detection_count,
    }
