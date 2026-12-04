from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from shapely.geometry import Point
from sklearn.cluster import DBSCAN
from sklearn.neighbors import BallTree
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.geo import EARTH_RADIUS_KM
from app.models import HeatSource, ThermalDetection


@dataclass
class ClassificationSummary:
    total: int
    stationary: int
    noise: int
    wildfire_candidates: int
    heat_sources_found: int


def _compute_frp_cv(frps: list[float | None]) -> tuple[float | None, float | None]:
    vals = [float(v) for v in frps if v is not None]
    if not vals:
        return None, None
    mean_v = float(np.mean(vals))
    if mean_v <= 0:
        return mean_v, None
    std_v = float(np.std(vals))
    return mean_v, std_v / mean_v


def classify_detections(
    db: Session,
    settings: Settings | None = None,
) -> ClassificationSummary:
    """Classify thermal detections into STATIONARY_HEAT_SOURCE, NOISE, or WILDFIRE_CANDIDATE.

    Strictly uses spatial, temporal, FRP, and confidence features; never inspects ID prefixes.
    """
    cfg = settings or get_settings()

    # Clear prior heat sources for idempotent re-classification
    db.execute(delete(HeatSource))
    detections = (
        db.execute(select(ThermalDetection).order_by(ThermalDetection.acq_time.asc()))
        .scalars()
        .all()
    )
    if not detections:
        db.commit()
        return ClassificationSummary(0, 0, 0, 0, 0)

    n = len(detections)
    coords_rad = np.radians([[d.latitude, d.longitude] for d in detections])
    tree = BallTree(coords_rad, metric="haversine")

    # 1. Identify persistent stationary heat sources (industrial flares, etc.)
    stat_radius_rad = cfg.STATIONARY_RADIUS_KM / EARTH_RADIUS_KM
    nbr_lists = tree.query_radius(coords_rad, r=stat_radius_rad)

    qualifying_indices: list[int] = []
    pass_sec = cfg.STATIONARY_PASS_BUCKET_HOURS * 3600

    for i, nbrs in enumerate(nbr_lists):
        if len(nbrs) < cfg.STATIONARY_MIN_DETECTIONS:
            continue
        days = {detections[j].acq_time.date() for j in nbrs}
        passes = {
            (
                int(detections[j].acq_time.timestamp() // pass_sec),
                detections[j].satellite or "UNK",
            )
            for j in nbrs
        }
        if (
            len(days) < cfg.STATIONARY_MIN_DISTINCT_DAYS
            and len(passes) < cfg.STATIONARY_MIN_DISTINCT_PASSES
        ):
            continue
        _, cv = _compute_frp_cv([detections[j].frp_mw for j in nbrs])
        if cv is not None and cv < cfg.STATIONARY_MAX_FRP_CV:
            qualifying_indices.append(i)

    stationary_idx_set: set[int] = set()
    heat_sources_created: list[HeatSource] = []

    if qualifying_indices:
        q_coords = coords_rad[qualifying_indices]
        comp_labels = DBSCAN(eps=stat_radius_rad, min_samples=1, metric="haversine").fit_predict(
            q_coords
        )

        for comp_id in sorted(set(comp_labels)):
            member_q = [
                qualifying_indices[k] for k, lbl in enumerate(comp_labels) if lbl == comp_id
            ]
            # Expand to all detections within STATIONARY_RADIUS_KM of component centroid
            c_lat = float(np.mean([detections[idx].latitude for idx in member_q]))
            c_lon = float(np.mean([detections[idx].longitude for idx in member_q]))
            c_nbrs = tree.query_radius(np.radians([[c_lat, c_lon]]), r=stat_radius_rad)[0]
            group_indices = sorted(set(member_q) | set(int(x) for x in c_nbrs))

            if len(group_indices) < cfg.STATIONARY_MIN_DETECTIONS:
                continue
            days = {detections[j].acq_time.date() for j in group_indices}
            passes = {
                (
                    int(detections[j].acq_time.timestamp() // pass_sec),
                    detections[j].satellite or "UNK",
                )
                for j in group_indices
            }
            mean_frp, cv = _compute_frp_cv([detections[j].frp_mw for j in group_indices])
            if (
                len(days) < cfg.STATIONARY_MIN_DISTINCT_DAYS
                and len(passes) < cfg.STATIONARY_MIN_DISTINCT_PASSES
            ):
                continue
            if cv is None or cv >= cfg.STATIONARY_MAX_FRP_CV:
                continue

            times = [detections[j].acq_time for j in group_indices]
            reasons = [
                f"high_density_within_{cfg.STATIONARY_RADIUS_KM}km(n={len(group_indices)})",
                f"persistent_temporal_span(days={len(days)},passes={len(passes)})",
                f"steady_frp_cv({cv:.3f}<{cfg.STATIONARY_MAX_FRP_CV})",
            ]
            hs = HeatSource(
                source_key=f"HS-{len(heat_sources_created) + 1:03d}",
                centroid_lat=float(np.mean([detections[j].latitude for j in group_indices])),
                centroid_lon=float(np.mean([detections[j].longitude for j in group_indices])),
                geom=Point(
                    float(np.mean([detections[j].longitude for j in group_indices])),
                    float(np.mean([detections[j].latitude for j in group_indices])),
                ),
                detection_count=len(group_indices),
                distinct_days=len(days),
                distinct_passes=len(passes),
                mean_frp_mw=mean_frp,
                frp_cv=cv,
                first_seen=min(times),
                last_seen=max(times),
                reasons=reasons,
            )
            db.add(hs)
            db.flush()
            heat_sources_created.append(hs)

            score = round(max(0.5, min(1.0, 1.0 - cv)), 4)
            for j in group_indices:
                stationary_idx_set.add(j)
                detections[j].classification = "STATIONARY_HEAT_SOURCE"
                detections[j].classification_score = score
                detections[j].classification_reasons = reasons
                detections[j].heat_source_id = hs.id
                detections[j].incident_id = None

    # 2. Classify remaining detections as NOISE vs WILDFIRE_CANDIDATE
    rem_indices = [i for i in range(n) if i not in stationary_idx_set]
    noise_count = 0
    candidate_count = 0

    if rem_indices:
        rem_coords = coords_rad[rem_indices]
        rem_tree = BallTree(rem_coords, metric="haversine")
        noise_rad = cfg.NOISE_NEIGHBOR_RADIUS_KM / EARTH_RADIUS_KM
        rem_nbrs = rem_tree.query_radius(rem_coords, r=noise_rad)
        time_sec = cfg.NOISE_NEIGHBOR_TIME_HOURS * 3600.0

        for pos, orig_idx in enumerate(rem_indices):
            det = detections[orig_idx]
            det_ts = det.acq_time.timestamp()
            st_neighbors = sum(
                1
                for other_pos in rem_nbrs[pos]
                if other_pos != pos
                and abs(detections[rem_indices[other_pos]].acq_time.timestamp() - det_ts)
                <= time_sec
            )

            not_high_conf = det.confidence_level != "high" or (
                det.confidence_pct is not None
                and det.confidence_pct < cfg.CONFIDENCE_NOMINAL_MAX_PCT
            )
            is_isolated = st_neighbors < cfg.NOISE_MIN_NEIGHBORS

            if is_isolated and not_high_conf:
                noise_count += 1
                det.classification = "NOISE"
                det.classification_score = 0.15
                det.classification_reasons = [
                    "isolated_no_spatiotemporal_neighbors",
                    "non_high_or_missing_confidence",
                ]
                det.heat_source_id = None
                det.incident_id = None
            else:
                candidate_count += 1
                reasons = []
                if st_neighbors >= cfg.NOISE_MIN_NEIGHBORS:
                    reasons.append(f"spatiotemporal_neighbors={st_neighbors}")
                if det.confidence_level == "high":
                    reasons.append("high_confidence")
                elif det.confidence_level == "nominal":
                    reasons.append("nominal_confidence")
                if det.frp_mw is not None and det.frp_mw >= 20.0:
                    reasons.append("elevated_frp")
                if not reasons:
                    reasons.append("non_isolated_or_confident_detection")

                conf_bonus = (
                    0.2
                    if det.confidence_level == "high"
                    else 0.1
                    if det.confidence_level == "nominal"
                    else 0.0
                )
                score = round(min(0.99, 0.35 + 0.08 * min(5, st_neighbors) + conf_bonus), 4)
                det.classification = "WILDFIRE_CANDIDATE"
                det.classification_score = score
                det.classification_reasons = reasons
                det.heat_source_id = None

    db.commit()
    return ClassificationSummary(
        total=n,
        stationary=len(stationary_idx_set),
        noise=noise_count,
        wildfire_candidates=candidate_count,
        heat_sources_found=len(heat_sources_created),
    )
