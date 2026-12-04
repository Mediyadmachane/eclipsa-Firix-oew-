from __future__ import annotations

import uuid
from datetime import UTC, datetime

from shapely.geometry import Point
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.geo import build_estimated_footprint, haversine_km
from app.engines.alerts import evaluate_alerts
from app.engines.fire.clustering import compute_severity
from app.engines.fire.evidence import compute_evidence_breakdown
from app.engines.spread import compute_incident_spread_and_threats, sample_environment
from app.engines.uav.planner import _evaluate_route, plan_uav_mission
from app.engines.uav.simulator import abort_mission
from app.models import (
    DecisionLog,
    HeatSource,
    Incident,
    IncidentSnapshot,
    ThermalDetection,
    UavDepot,
    UavMission,
    WindTerrainGrid,
)


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(UTC)
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _ingest_synthetic_detections(
    db: Session,
    det_inputs: list[dict],
    event_time: datetime,
    cfg: Settings,
) -> list[Incident]:
    """Insert synthetic detections and update/create matching incidents preserving existing IDs."""
    active_incidents = db.execute(select(Incident)).scalars().all()
    touched: dict[int, Incident] = {}

    new_dets_by_inc: dict[int, list[ThermalDetection]] = {}
    unmatched: list[ThermalDetection] = []

    for item in det_inputs:
        lat = float(item["lat"])
        lon = float(item["lon"])
        frp = float(item.get("frp_mw", 50.0))
        acq = _ensure_utc(item.get("acq_time")) if item.get("acq_time") else event_time
        conf_raw = str(item.get("confidence", "high"))
        det = ThermalDetection(
            detection_id=f"SYN_{uuid.uuid4().hex[:10].upper()}",
            source="synthetic",
            latitude=lat,
            longitude=lon,
            geom=Point(lon, lat),
            acq_time=acq,
            acq_time_raw=acq.isoformat(),
            frp_mw=frp,
            confidence_raw=conf_raw,
            confidence_level="high",
            confidence_pct=None,
            satellite=str(item.get("satellite", "SYNTH_SIM")),
            daynight="D",
            is_partial=False,
            classification="WILDFIRE_CANDIDATE",
            classification_score=0.95,
            classification_reasons=["synthetic_injected_detection"],
            raw_payload=dict(item),
        )
        db.add(det)

        # Match to nearest active incident within link radius or footprint
        best_inc: Incident | None = None
        best_dist = float("inf")
        pt = Point(lon, lat)
        for inc in active_incidents:
            dist = haversine_km(lat, lon, inc.centroid_lat, inc.centroid_lon)
            if dist <= cfg.INCIDENT_LINK_CENTROID_KM or inc.footprint_geom.intersects(pt):
                if dist < best_dist:
                    best_dist = dist
                    best_inc = inc

        if best_inc is not None:
            det.incident_id = best_inc.id
            new_dets_by_inc.setdefault(best_inc.id, []).append(det)
            touched[best_inc.id] = best_inc
        else:
            unmatched.append(det)

    db.flush()

    # Update touched incidents in-place
    for inc_id, inc in touched.items():
        all_inc_dets = (
            db.execute(select(ThermalDetection).where(ThermalDetection.incident_id == inc_id))
            .scalars()
            .all()
        )
        pts = [(d.latitude, d.longitude) for d in all_inc_dets]
        if not pts:
            continue
        old_area = inc.area_km2
        old_frp = inc.total_frp_mw
        old_lat, old_lon = inc.centroid_lat, inc.centroid_lon

        fp, area_km2, c_lat, c_lon = build_estimated_footprint(pts, cfg.PIXEL_HALF_WIDTH_KM)
        frps = [d.frp_mw for d in all_inc_dets if d.frp_mw is not None]
        total_frp = float(sum(frps))
        max_frp = float(max(frps)) if frps else 0.0

        inc.footprint_geom = fp
        inc.area_km2 = round(area_km2, 4)
        inc.centroid_lat = c_lat
        inc.centroid_lon = c_lon
        inc.detection_count = len(all_inc_dets)
        inc.total_frp_mw = round(total_frp, 2)
        inc.max_frp_mw = round(max_frp, 2)
        inc.last_seen = max(_ensure_utc(d.acq_time) for d in all_inc_dets)
        inc.severity = compute_severity(area_km2, total_frp, cfg)
        heat_sources = db.execute(select(HeatSource)).scalars().all()
        inc.evidence_breakdown = compute_evidence_breakdown(
            centroid_lat=c_lat,
            centroid_lon=c_lon,
            detections=all_inc_dets,
            heat_sources=heat_sources,
            last_seen=inc.last_seen,
            now=event_time,
        )

        area_delta = round(((area_km2 - old_area) / old_area * 100.0) if old_area > 0 else 0.0, 2)
        frp_delta = round(((total_frp - old_frp) / old_frp * 100.0) if old_frp > 0 else 0.0, 2)
        drift = round(haversine_km(old_lat, old_lon, c_lat, c_lon), 3)
        trend = "GROWING" if area_delta >= 15.0 else ("MOVING" if drift >= 0.5 else "STABLE")

        db.add(
            IncidentSnapshot(
                incident_id=inc.id,
                window_start=event_time,
                window_end=event_time,
                centroid_lat=c_lat,
                centroid_lon=c_lon,
                footprint_geom=fp,
                area_km2=inc.area_km2,
                detection_count=inc.detection_count,
                total_frp_mw=inc.total_frp_mw,
                max_frp_mw=inc.max_frp_mw,
                area_delta_pct=area_delta,
                centroid_drift_km=drift,
                frp_delta_pct=frp_delta,
                trend=trend,
            )
        )

    # Create a new incident if >= 1 synthetic ignition point wasn't matched
    if unmatched:
        pts = [(d.latitude, d.longitude) for d in unmatched]
        fp, area_km2, c_lat, c_lon = build_estimated_footprint(pts, cfg.PIXEL_HALF_WIDTH_KM)
        frps = [d.frp_mw for d in unmatched if d.frp_mw is not None]
        total_frp = float(sum(frps))
        max_frp = float(max(frps)) if frps else 0.0
        new_inc = Incident(
            incident_code=f"INC-SYN-{uuid.uuid4().hex[:4].upper()}",
            name=f"Synthetic Wildfire ({c_lat:.2f}N, {c_lon:.2f}E)",
            status="ACTIVE",
            severity=compute_severity(area_km2, total_frp, cfg),
            boundary_status="estimated",
            centroid_lat=c_lat,
            centroid_lon=c_lon,
            footprint_geom=fp,
            area_km2=round(area_km2, 4),
            detection_count=len(unmatched),
            total_frp_mw=round(total_frp, 2),
            max_frp_mw=round(max_frp, 2),
            first_seen=min(d.acq_time for d in unmatched),
            last_seen=max(d.acq_time for d in unmatched),
            lifecycle_state="CONFIRMED" if len(unmatched) >= 3 else "DETECTED",
            evidence_breakdown=compute_evidence_breakdown(
                centroid_lat=c_lat,
                centroid_lon=c_lon,
                detections=unmatched,
                heat_sources=db.execute(select(HeatSource)).scalars().all(),
                last_seen=max(d.acq_time for d in unmatched),
                now=event_time,
            ),
        )
        db.add(new_inc)
        db.flush()
        for d in unmatched:
            d.incident_id = new_inc.id
        db.add(
            IncidentSnapshot(
                incident_id=new_inc.id,
                window_start=new_inc.first_seen,
                window_end=new_inc.last_seen,
                centroid_lat=c_lat,
                centroid_lon=c_lon,
                footprint_geom=fp,
                area_km2=new_inc.area_km2,
                detection_count=new_inc.detection_count,
                total_frp_mw=new_inc.total_frp_mw,
                max_frp_mw=new_inc.max_frp_mw,
                trend="NEW",
            )
        )
        touched[new_inc.id] = new_inc

    db.commit()
    return list(touched.values())


def _apply_wind_override(db: Session, override: dict, event_time: datetime) -> str:
    """Apply a wind override to a targeted grid_id (or nearest grid to lat/lon, or all grids)."""
    grid_id = override.get("grid_id")
    all_rows = db.execute(select(WindTerrainGrid)).scalars().all()
    if not all_rows:
        lat = float(override.get("lat") or 36.66)
        lon = float(override.get("lon") or 4.24)
        row = WindTerrainGrid(
            grid_id=grid_id or "G_OVERRIDE",
            latitude=lat,
            longitude=lon,
            geom=Point(lon, lat),
            timestamp=event_time,
            wind_speed_kmh=float(override["wind_speed_kmh"]),
            wind_bearing_deg=float(override["wind_bearing_deg"]) % 360.0,
            terrain_slope_deg=float(override.get("terrain_slope_deg") or 10.0),
            fuel_dryness_index=float(override.get("fuel_dryness_index") or 0.8),
            is_override=True,
            raw_payload=dict(override),
        )
        db.add(row)
        db.commit()
        return row.grid_id

    if grid_id is None and override.get("lat") is not None and override.get("lon") is not None:
        tlat, tlon = float(override["lat"]), float(override["lon"])
        nearest = min(all_rows, key=lambda r: haversine_km(tlat, tlon, r.latitude, r.longitude))
        grid_id = nearest.grid_id

    target_rows = [r for r in all_rows if r.grid_id == grid_id] if grid_id else all_rows
    for row in target_rows:
        row.wind_speed_kmh = float(override["wind_speed_kmh"])
        row.wind_bearing_deg = float(override["wind_bearing_deg"]) % 360.0
        if override.get("terrain_slope_deg") is not None:
            row.terrain_slope_deg = float(override["terrain_slope_deg"])
        if override.get("fuel_dryness_index") is not None:
            row.fuel_dryness_index = float(override["fuel_dryness_index"])
        row.is_override = True

    db.commit()
    return grid_id or "ALL_GRIDS"


def _apply_depot_update(db: Session, depot_upd: dict) -> UavDepot:
    depot_ref = depot_upd["depot_id"]
    depot = db.execute(
        select(UavDepot).where(UavDepot.depot_id == str(depot_ref))
    ).scalar_one_or_none()
    if depot is None:
        raise ValueError(f"Depot '{depot_ref}' not found")

    if depot_upd.get("max_battery_min") is not None:
        depot.max_battery_min = float(depot_upd["max_battery_min"])
    if depot_upd.get("max_safe_wind_kmh") is not None:
        depot.max_safe_wind_kmh = float(depot_upd["max_safe_wind_kmh"])
    if depot_upd.get("mandatory_rtb_reserve_pct") is not None:
        depot.mandatory_rtb_reserve_pct = float(depot_upd["mandatory_rtb_reserve_pct"])
    if depot_upd.get("cruise_airspeed_kmh") is not None:
        depot.cruise_airspeed_kmh = float(depot_upd["cruise_airspeed_kmh"])
    db.commit()
    db.refresh(depot)
    return depot


def adapt_uav_missions(
    db: Session,
    trigger_reason: str,
    footprint_changed_ids: set[int] | None = None,
    event_time: datetime | None = None,
    settings: Settings | None = None,
) -> list[DecisionLog]:
    """Re-evaluate PLANNED and ACTIVE UAV missions (CONTINUE / REROUTE / ABORT / GROUND)."""
    cfg = settings or get_settings()
    footprint_changed_ids = footprint_changed_ids or set()
    ref_time = _ensure_utc(event_time)

    missions = (
        db.execute(select(UavMission).where(UavMission.status.in_(["PLANNED", "ACTIVE"])))
        .scalars()
        .all()
    )
    decisions: list[DecisionLog] = []

    for m in missions:
        inc = db.get(Incident, m.incident_id)
        depot = db.get(UavDepot, m.depot_id)
        if inc is None or depot is None:
            continue

        env = sample_environment(db, inc.centroid_lat, inc.centroid_lon, ref_time, cfg)
        m.wind_speed_kmh = env.wind_speed_kmh
        m.downwind_bearing_deg = env.downwind_bearing_deg

        # Case 1: PLANNED mission -> re-plan from depot; GROUND if NO_GO
        if m.status == "PLANNED":
            new_plan = plan_uav_mission(db, inc, depot, at_time=inc.last_seen, settings=cfg)
            if not new_plan.feasible:
                m.status = "GROUNDED"
                m.feasibility_status = "NO_GO"
                m.coverage_type = "NONE"
                m.current_phase = "GROUNDED"
                m.reasons = new_plan.reasons
                dec = DecisionLog(
                    mission_id=m.id,
                    incident_id=inc.id,
                    decision="GROUND",
                    reason=f"{trigger_reason} -> {'; '.join(new_plan.reasons)}",
                    details={"wind_speed_kmh": env.wind_speed_kmh},
                )
                db.add(dec)
                decisions.append(dec)
            elif inc.id in footprint_changed_ids or len(new_plan.waypoints) != len(m.waypoints):
                m.waypoints = new_plan.waypoints
                m.feasibility_status = new_plan.feasibility_status
                m.coverage_type = new_plan.coverage_type
                m.planned_distance_km = new_plan.planned_distance_km
                m.planned_duration_min = new_plan.planned_duration_min
                m.estimated_battery_used_pct = new_plan.estimated_battery_used_pct
                m.planned_coverage_pct = new_plan.planned_coverage_pct
                m.reasons = new_plan.reasons
                dec = DecisionLog(
                    mission_id=m.id,
                    incident_id=inc.id,
                    decision="REROUTE",
                    reason=(
                        f"{trigger_reason} -> replanned pre-launch route "
                        f"({new_plan.coverage_type})."
                    ),
                    details={"waypoints": len(new_plan.waypoints)},
                )
                db.add(dec)
                decisions.append(dec)
            else:
                dec = DecisionLog(
                    mission_id=m.id,
                    incident_id=inc.id,
                    decision="CONTINUE",
                    reason=f"{trigger_reason} -> planned mission remains valid.",
                    details={"wind_speed_kmh": env.wind_speed_kmh},
                )
                db.add(dec)
                decisions.append(dec)
            continue

        # Case 2: ACTIVE airborne mission
        if env.wind_speed_kmh > depot.max_safe_wind_kmh:
            reason = (
                f"{trigger_reason} -> wind {env.wind_speed_kmh:.1f} km/h exceeds "
                f"max safe wind {depot.max_safe_wind_kmh:.1f} km/h; commanding immediate RTB."
            )
            abort_mission(db, m, reason=reason, decision_label="ABORT_AND_RETURN")
            last_dec = (
                db.execute(
                    select(DecisionLog)
                    .where(DecisionLog.mission_id == m.id)
                    .order_by(DecisionLog.id.desc())
                )
                .scalars()
                .first()
            )
            if last_dec:
                decisions.append(last_dec)
            continue

        # Check remaining scan waypoints from current position and current battery
        remaining_scan = [
            (w["lat"], w["lon"])
            for w in m.waypoints[m.current_waypoint_idx :]
            if w["phase"] == "SCANNING"
        ]

        # If incident footprint expanded while airborne, re-generate full scan from current pos
        if inc.id in footprint_changed_ids:
            replan = plan_uav_mission(
                db,
                inc,
                depot,
                at_time=inc.last_seen,
                start_lat=m.current_lat,
                start_lon=m.current_lon,
                start_battery_pct=m.current_battery_pct,
                settings=cfg,
            )
            if not replan.feasible:
                reason = (
                    f"{trigger_reason} -> replanning from current position infeasible "
                    f"({'; '.join(replan.reasons)}); commanding RTB."
                )
                abort_mission(db, m, reason=reason, decision_label="ABORT_AND_RETURN")
                last_dec = (
                    db.execute(
                        select(DecisionLog)
                        .where(DecisionLog.mission_id == m.id)
                        .order_by(DecisionLog.id.desc())
                    )
                    .scalars()
                    .first()
                )
                if last_dec:
                    decisions.append(last_dec)
            else:
                visited = m.waypoints[: max(1, m.current_waypoint_idx)]
                new_tail = replan.waypoints[1:]
                for offset, wp in enumerate(new_tail):
                    wp["seq"] = len(visited) + offset
                m.waypoints = visited + new_tail
                m.current_waypoint_idx = len(visited)
                m.feasibility_status = replan.feasibility_status
                m.coverage_type = replan.coverage_type
                m.planned_coverage_pct = replan.planned_coverage_pct
                dec = DecisionLog(
                    mission_id=m.id,
                    incident_id=inc.id,
                    decision="REROUTE",
                    reason=(
                        f"{trigger_reason} -> rerouted airborne UAV from "
                        f"({m.current_lat:.3f}, {m.current_lon:.3f}) for updated footprint "
                        f"({replan.coverage_type}, {replan.planned_coverage_pct:.1f}%)."
                    ),
                    details={
                        "battery_pct": m.current_battery_pct,
                        "new_waypoints": len(m.waypoints),
                    },
                )
                db.add(dec)
                decisions.append(dec)
            continue

        # Otherwise check if current remaining scan waypoints still pass RTB reserve check
        ok, _, _, _, _, fail_reason = _evaluate_route(
            m.current_lat,
            m.current_lon,
            m.current_battery_pct,
            remaining_scan,
            depot,
            env.wind_speed_kmh,
            env.downwind_bearing_deg,
            start_phase="REROUTE",
        )
        if ok:
            dec = DecisionLog(
                mission_id=m.id,
                incident_id=inc.id,
                decision="CONTINUE",
                reason=(
                    f"{trigger_reason} -> verified safe RTB & reserve "
                    f"({m.current_battery_pct:.1f}% battery, wind {env.wind_speed_kmh:.1f} km/h)."
                ),
                details={
                    "wind_speed_kmh": env.wind_speed_kmh,
                    "battery_pct": m.current_battery_pct,
                },
            )
            db.add(dec)
            decisions.append(dec)
        else:
            # Try partial reroute on remaining waypoints
            partial_plan = plan_uav_mission(
                db,
                inc,
                depot,
                at_time=inc.last_seen,
                start_lat=m.current_lat,
                start_lon=m.current_lon,
                start_battery_pct=m.current_battery_pct,
                scan_waypoints_override=remaining_scan,
                settings=cfg,
            )
            if partial_plan.feasible:
                visited = m.waypoints[: max(1, m.current_waypoint_idx)]
                new_tail = partial_plan.waypoints[1:]
                for offset, wp in enumerate(new_tail):
                    wp["seq"] = len(visited) + offset
                m.waypoints = visited + new_tail
                m.current_waypoint_idx = len(visited)
                m.feasibility_status = partial_plan.feasibility_status
                m.coverage_type = partial_plan.coverage_type
                dec = DecisionLog(
                    mission_id=m.id,
                    incident_id=inc.id,
                    decision="REROUTE",
                    reason=(
                        f"{trigger_reason} -> {fail_reason}; rerouted to partial scan "
                        f"with safe RTB reserve."
                    ),
                    details={"battery_pct": m.current_battery_pct},
                )
                db.add(dec)
                decisions.append(dec)
            else:
                reason = (
                    f"{trigger_reason} -> {fail_reason}; RTB reserve cannot be met, "
                    f"commanding immediate ABORT_AND_RETURN."
                )
                abort_mission(db, m, reason=reason, decision_label="ABORT_AND_RETURN")
                last_dec = (
                    db.execute(
                        select(DecisionLog)
                        .where(DecisionLog.mission_id == m.id)
                        .order_by(DecisionLog.id.desc())
                    )
                    .scalars()
                    .first()
                )
                if last_dec:
                    decisions.append(last_dec)

    db.commit()
    for d in decisions:
        db.refresh(d)
    return decisions


def process_injected_event(
    db: Session,
    synthetic_detections: list[dict] | None = None,
    wind_override: dict | None = None,
    depot_update: dict | None = None,
    event_time: datetime | None = None,
    settings: Settings | None = None,
) -> dict:
    """Run full reactive loop: apply event -> recompute -> alerts -> UAV."""
    cfg = settings or get_settings()
    ts = _ensure_utc(event_time)
    triggers: list[str] = []
    footprint_changed_ids: set[int] = set()

    if synthetic_detections:
        touched = _ingest_synthetic_detections(db, synthetic_detections, ts, cfg)
        footprint_changed_ids = {i.id for i in touched}
        triggers.append(f"Injected {len(synthetic_detections)} synthetic detections")

    if wind_override:
        gid = _apply_wind_override(db, wind_override, ts)
        triggers.append(
            f"Wind override on {gid}: {wind_override['wind_speed_kmh']} km/h "
            f"@ {wind_override['wind_bearing_deg']} deg"
        )

    if depot_update:
        dep = _apply_depot_update(db, depot_update)
        triggers.append(f"Depot {dep.depot_id} limits updated")

    # Recompute spread & threats for affected (or all active) incidents
    if wind_override or not footprint_changed_ids:
        incidents = db.execute(select(Incident)).scalars().all()
    else:
        incidents = [db.get(Incident, iid) for iid in footprint_changed_ids]
        incidents = [i for i in incidents if i is not None]

    for inc in incidents:
        compute_incident_spread_and_threats(db, inc, at_time=inc.last_seen, settings=cfg)

    alerts = evaluate_alerts(db, now=ts, settings=cfg)
    sent_alerts = [a for a in alerts if a.status == "SENT"]
    suppressed_alerts = [a for a in alerts if a.status == "SUPPRESSED"]

    trigger_summary = "; ".join(triggers) or "Manual adaptation trigger"
    decisions = adapt_uav_missions(
        db,
        trigger_reason=trigger_summary,
        footprint_changed_ids=footprint_changed_ids,
        event_time=ts,
        settings=cfg,
    )

    return {
        "trigger": trigger_summary,
        "event_time": ts,
        "incidents_recomputed": len(incidents),
        "alerts_sent": len(sent_alerts),
        "alerts_suppressed": len(suppressed_alerts),
        "decisions": decisions,
    }
