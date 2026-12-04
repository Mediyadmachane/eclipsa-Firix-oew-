from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
from shapely.geometry import Polygon
from sklearn.cluster import DBSCAN
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.geo import EARTH_RADIUS_KM, build_estimated_footprint, haversine_km
from app.engines.fire.evidence import compute_evidence_breakdown
from app.models import EonetEvent, HeatSource, Incident, IncidentSnapshot, ThermalDetection


def compute_severity(area_km2: float, total_frp_mw: float, cfg: Settings) -> str:
    if total_frp_mw >= cfg.SEVERITY_CRITICAL_FRP_MW or area_km2 >= cfg.SEVERITY_CRITICAL_AREA_KM2:
        return "CRITICAL"
    if total_frp_mw >= cfg.SEVERITY_HIGH_FRP_MW or area_km2 >= cfg.SEVERITY_HIGH_AREA_KM2:
        return "HIGH"
    if total_frp_mw >= cfg.SEVERITY_MEDIUM_FRP_MW or area_km2 >= cfg.SEVERITY_MEDIUM_AREA_KM2:
        return "MEDIUM"
    return "LOW"


def _compute_trend(
    prev: IncidentSnapshot | None,
    area_km2: float,
    c_lat: float,
    c_lon: float,
    total_frp_mw: float,
) -> tuple[float | None, float | None, float | None, str]:
    if prev is None:
        return None, None, None, "NEW"
    area_delta = ((area_km2 - prev.area_km2) / prev.area_km2 * 100.0) if prev.area_km2 > 0 else 0.0
    drift = haversine_km(prev.centroid_lat, prev.centroid_lon, c_lat, c_lon)
    frp_delta = (
        ((total_frp_mw - prev.total_frp_mw) / prev.total_frp_mw * 100.0)
        if prev.total_frp_mw > 0
        else 0.0
    )
    if area_delta >= 15.0:
        trend = "GROWING"
    elif area_delta <= -15.0:
        trend = "SHRINKING"
    elif drift >= 0.5:
        trend = "MOVING"
    else:
        trend = "STABLE"
    return round(area_delta, 2), round(drift, 3), round(frp_delta, 2), trend


def _match_eonet_wildfire(
    footprint: Polygon,
    c_lat: float,
    c_lon: float,
    first_seen: datetime,
    last_seen: datetime,
    wildfire_events: list[EonetEvent],
    cfg: Settings,
) -> tuple[str | None, float | None, str | None]:
    best_event: EonetEvent | None = None
    best_dist = float("inf")
    time_pad = timedelta(hours=cfg.EONET_MATCH_TIME_HOURS)

    for ev in wildfire_events:
        if ev.event_date is not None:
            if not (first_seen - time_pad <= ev.event_date <= last_seen + time_pad):
                continue
        ev_c = ev.geom.centroid
        dist_km = (
            0.0
            if footprint.intersects(ev.geom)
            else haversine_km(c_lat, c_lon, float(ev_c.y), float(ev_c.x))
        )
        if dist_km <= cfg.EONET_MATCH_MAX_DIST_KM and dist_km < best_dist:
            best_dist = dist_km
            best_event = ev

    if best_event is None:
        return None, None, None
    return best_event.event_id, round(best_dist, 3), best_event.boundary_status


def cluster_and_build_incidents(
    db: Session,
    settings: Settings | None = None,
) -> list[Incident]:
    """Cluster WILDFIRE_CANDIDATE detections per rolling window and link into Incidents."""
    cfg = settings or get_settings()

    # Reset incident associations and rebuild deterministically
    candidates = (
        db.execute(
            select(ThermalDetection)
            .where(ThermalDetection.classification == "WILDFIRE_CANDIDATE")
            .order_by(ThermalDetection.acq_time.asc())
        )
        .scalars()
        .all()
    )
    for det in candidates:
        det.incident_id = None
    db.execute(delete(IncidentSnapshot))
    db.execute(delete(Incident))
    db.flush()

    if not candidates:
        db.commit()
        return []

    wildfire_events = (
        db.execute(select(EonetEvent).where(EonetEvent.category == "wildfires")).scalars().all()
    )
    heat_sources = db.execute(select(HeatSource)).scalars().all()

    min_t = candidates[0].acq_time
    max_t = candidates[-1].acq_time
    win_delta = timedelta(hours=cfg.ROLLING_WINDOW_HOURS)
    step_delta = timedelta(hours=cfg.ROLLING_STEP_HOURS)
    eps_rad = cfg.DBSCAN_EPS_KM / EARTH_RADIUS_KM

    # Track per-incident detection indices and latest snapshot state
    incident_records: list[dict] = []

    cursor = min_t
    while cursor <= max_t:
        win_end = cursor + win_delta
        win_dets = [d for d in candidates if cursor <= d.acq_time < win_end]
        if not win_dets and cursor == max_t:
            win_dets = [d for d in candidates if d.acq_time == max_t]

        if len(win_dets) >= cfg.DBSCAN_MIN_SAMPLES:
            coords_rad = np.radians([[d.latitude, d.longitude] for d in win_dets])
            labels = DBSCAN(
                eps=eps_rad, min_samples=cfg.DBSCAN_MIN_SAMPLES, metric="haversine"
            ).fit_predict(coords_rad)

            for lbl in sorted(set(labels)):
                if lbl == -1:
                    continue
                cluster_dets = [win_dets[i] for i, x in enumerate(labels) if x == lbl]
                pts = [(d.latitude, d.longitude) for d in cluster_dets]
                footprint, area_km2, c_lat, c_lon = build_estimated_footprint(
                    pts, cfg.PIXEL_HALF_WIDTH_KM
                )
                frps = [d.frp_mw for d in cluster_dets if d.frp_mw is not None]
                total_frp = float(sum(frps))
                max_frp = float(max(frps)) if frps else 0.0

                # Link to existing active incident by centroid proximity or footprint overlap
                matched_rec = None
                best_link_dist = float("inf")
                for rec in incident_records:
                    dist = haversine_km(rec["centroid_lat"], rec["centroid_lon"], c_lat, c_lon)
                    if dist <= cfg.INCIDENT_LINK_CENTROID_KM or footprint.intersects(
                        rec["footprint"]
                    ):
                        if dist < best_link_dist:
                            best_link_dist = dist
                            matched_rec = rec

                if matched_rec is None:
                    matched_rec = {
                        "detections": [],
                        "snapshots": [],
                        "centroid_lat": c_lat,
                        "centroid_lon": c_lon,
                        "footprint": footprint,
                    }
                    incident_records.append(matched_rec)

                prev_snap = matched_rec["snapshots"][-1] if matched_rec["snapshots"] else None
                area_d, drift, frp_d, trend = _compute_trend(
                    prev_snap, area_km2, c_lat, c_lon, total_frp
                )
                snap = IncidentSnapshot(
                    window_start=cursor,
                    window_end=win_end,
                    centroid_lat=c_lat,
                    centroid_lon=c_lon,
                    footprint_geom=footprint,
                    area_km2=round(area_km2, 4),
                    detection_count=len(cluster_dets),
                    total_frp_mw=round(total_frp, 2),
                    max_frp_mw=round(max_frp, 2),
                    area_delta_pct=area_d,
                    centroid_drift_km=drift,
                    frp_delta_pct=frp_d,
                    trend=trend,
                )
                matched_rec["snapshots"].append(snap)
                matched_rec["detections"].extend(cluster_dets)
                matched_rec["centroid_lat"] = c_lat
                matched_rec["centroid_lon"] = c_lon
                matched_rec["footprint"] = footprint

        cursor += step_delta
        if step_delta.total_seconds() <= 0:
            break

    created_incidents: list[Incident] = []
    for idx, rec in enumerate(incident_records, start=1):
        # Dedupe detections across overlapping windows
        unique_dets = list({d.id: d for d in rec["detections"]}.values())
        pts = [(d.latitude, d.longitude) for d in unique_dets]
        cum_footprint, area_km2, c_lat, c_lon = build_estimated_footprint(
            pts, cfg.PIXEL_HALF_WIDTH_KM
        )
        frps = [d.frp_mw for d in unique_dets if d.frp_mw is not None]
        total_frp = float(sum(frps))
        max_frp = float(max(frps)) if frps else 0.0
        first_seen = min(d.acq_time for d in unique_dets)
        last_seen = max(d.acq_time for d in unique_dets)
        severity = compute_severity(area_km2, total_frp, cfg)
        ev_id, ev_dist, ev_bstatus = _match_eonet_wildfire(
            cum_footprint, c_lat, c_lon, first_seen, last_seen, wildfire_events, cfg
        )
        evidence = compute_evidence_breakdown(
            centroid_lat=c_lat,
            centroid_lon=c_lon,
            detections=unique_dets,
            heat_sources=heat_sources,
            last_seen=last_seen,
            now=last_seen,
        )

        inc = Incident(
            incident_code=f"INC-{idx:03d}",
            name=f"Wildfire Zone {idx} ({c_lat:.2f}N, {c_lon:.2f}E)",
            status="ACTIVE",
            severity=severity,
            boundary_status="estimated",
            centroid_lat=c_lat,
            centroid_lon=c_lon,
            footprint_geom=cum_footprint,
            area_km2=round(area_km2, 4),
            detection_count=len(unique_dets),
            total_frp_mw=round(total_frp, 2),
            max_frp_mw=round(max_frp, 2),
            first_seen=first_seen,
            last_seen=last_seen,
            eonet_event_id=ev_id,
            eonet_match_distance_km=ev_dist,
            eonet_boundary_status=ev_bstatus,
            lifecycle_state="CONFIRMED" if len(unique_dets) >= 3 else "DETECTED",
            evidence_breakdown=evidence,
            snapshots=rec["snapshots"],
        )
        db.add(inc)
        db.flush()
        for d in unique_dets:
            d.incident_id = inc.id
        created_incidents.append(inc)

    db.commit()
    for inc in created_incidents:
        db.refresh(inc)
    return created_incidents
