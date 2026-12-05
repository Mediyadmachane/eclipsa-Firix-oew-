from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from shapely.geometry import mapping
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.operations import (
    _check_team_leader_or_solo,
    _infer_team_region,
    _sanitize_team_status,
)
from app.api.v1.phase2 import _incident_to_out
from app.api.v1.realtime import get_live_wind
from app.core.realtime import event_broker
from app.core.security import get_user_membership, record_audit_log, require_roles
from app.db.session import get_db
from app.engines.spread import compute_incident_spread_and_threats
from app.models import (
    AlertLog,
    AuditLog,
    CitizenReport,
    EmergencyTeam,
    FieldReport,
    Geofence,
    Incident,
    IncidentSnapshot,
    Intervention,
    InterventionHistory,
    TeamMember,
    ThermalDetection,
    UavMission,
    User,
    WindTerrainGrid,
)
from app.schemas.phase10 import FieldReportOut

router = APIRouter(tags=["rescue-team-portal"])
_require_ops = require_roles("ADMIN", "EMERGENCY_TEAM")

TeamAvailabilityLiteral = Literal[
    "AVAILABLE",
    "STANDBY",
    "EN_ROUTE",
    "ON_SCENE",
    "UNAVAILABLE",
]


class UpdateAvailabilityRequest(BaseModel):
    availability_status: TeamAvailabilityLiteral
    note: str | None = Field(default=None, max_length=255)


class CreateDirectFieldReportRequest(BaseModel):
    incident_id: int
    intervention_id: int | None = None
    title: str | None = Field(default=None, max_length=255)
    category: str = Field(default="FIELD_OBSERVATION", max_length=64)
    description: str = Field(min_length=3)
    observed_at: datetime | None = None
    notes: str | None = None
    save_as_draft: bool = False


class UpdateFieldReportRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    category: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, min_length=3)
    notes: str | None = None
    submit: bool = False
    review_status: Literal["PENDING", "UNDER_REVIEW", "REVIEWED", "REVISION_REQUESTED"] | None = None
    admin_feedback: str | None = None


def _resolve_team_for_ops(db: Session, user: User) -> tuple[EmergencyTeam, bool]:
    """Return the authenticated caller's EmergencyTeam and whether they hold leader authority."""
    mem = get_user_membership(db, user.id)
    if mem is not None:
        team = db.get(EmergencyTeam, mem.team_id)
        if team is not None:
            is_leader = True if user.role == "ADMIN" else _check_team_leader_or_solo(db, mem)
            return team, is_leader
    if user.role == "ADMIN":
        first = db.execute(select(EmergencyTeam).order_by(EmergencyTeam.id.asc())).scalars().first()
        if first is not None:
            return first, True
    raise HTTPException(
        status_code=403,
        detail="Authenticated user is not assigned to an emergency rescue team.",
    )


def _team_assigned_incident_ids(db: Session, team: EmergencyTeam) -> set[int]:
    ids = {
        row[0]
        for row in db.execute(
            select(Intervention.incident_id).where(Intervention.team_id == team.id)
        ).all()
    }
    if team.assigned_incident_id is not None:
        ids.add(team.assigned_incident_id)
    return ids


def _infer_region_label(inc: Incident) -> str:
    name = (inc.name or "").lower()
    if 36.2 <= inc.centroid_lat <= 37.1 and 3.5 <= inc.centroid_lon <= 4.8:
        return "Tizi Ouzou / Kabylie, Algeria"
    if 36.3 <= inc.centroid_lat <= 37.1 and 7.6 <= inc.centroid_lon <= 8.7:
        return "El Tarf / North-East, Algeria"
    if 36.3 <= inc.centroid_lat <= 37.0 and 4.8 <= inc.centroid_lon <= 5.6:
        return "Bejaia / Coastal Kabylie, Algeria"
    if 35.6 <= inc.centroid_lat <= 36.5 and 1.0 <= inc.centroid_lon <= 2.3:
        return "Chlef / Ouarsenis, Algeria"
    if "zone" in name:
        return f"Sector ({inc.centroid_lat:.2f}N, {inc.centroid_lon:.2f}E)"
    return f"({inc.centroid_lat:.2f}N, {inc.centroid_lon:.2f}E)"


def _infer_classification_label(inc: Incident) -> str:
    ev = inc.evidence_breakdown if isinstance(inc.evidence_breakdown, dict) else {}
    ctx = str(ev.get("industrial_context") or "").upper()
    if ctx in {"NEAR_KNOWN_STATIONARY_HEAT_SOURCE", "POSSIBLE_NORMAL_INDUSTRIAL_HEAT"}:
        return "NEAR_STATIONARY_HEAT"
    if ctx == "UNUSUAL_HEAT_NEAR_INDUSTRIAL_SITE":
        return "WILDFIRE_NEAR_INDUSTRIAL_SITE"
    if inc.status == "FALSE_ALARM" or inc.lifecycle_state == "FALSE_ALARM":
        return "FALSE_ALARM"
    if inc.eonet_event_id:
        return "CONFIRMED_WILDFIRE_EVENT"
    return "WILDFIRE_CANDIDATE"


def _derive_instrument(satellite: str | None) -> str | None:
    if not satellite:
        return None
    up = satellite.upper()
    if "VIIRS" in up:
        return "VIIRS"
    if "MODIS" in up:
        return "MODIS"
    return None


def _field_report_to_out(db: Session, r: FieldReport) -> FieldReportOut:
    inc = db.get(Incident, r.incident_id)
    tm = db.get(EmergencyTeam, r.team_id) if r.team_id else None
    author = db.get(User, r.author_user_id) if r.author_user_id else None
    return FieldReportOut(
        id=r.id,
        incident_id=r.incident_id,
        incident_code=inc.incident_code if inc else None,
        intervention_id=r.intervention_id,
        team_id=r.team_id,
        team_code=tm.team_code if tm else None,
        author_email=author.email if author else None,
        title=getattr(r, "title", None),
        category=r.category,
        description=r.description,
        observed_at=r.observed_at,
        notes=r.notes,
        review_status=r.review_status,
        admin_feedback=r.admin_feedback,
        created_at=r.created_at,
    )


@router.get("/team/overview")
def get_team_overview(
    user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> dict[str, Any]:
    team, is_leader = _resolve_team_for_ops(db, user)
    members_rows = db.execute(
        select(TeamMember, User)
        .join(User, TeamMember.user_id == User.id)
        .where(TeamMember.team_id == team.id)
    ).all()
    leader_user = next((u for tm, u in members_rows if tm.is_leader), None)
    assigned_inc = db.get(Incident, team.assigned_incident_id) if team.assigned_incident_id else None
    return {
        "team_id": team.id,
        "team_code": team.team_code,
        "team_name": team.name,
        "organization": "Algerian Civil Protection & Forestry Response",
        "region": _infer_team_region(team, user),
        "station_lat": team.station_lat,
        "station_lon": team.station_lon,
        "current_lat": team.current_lat,
        "current_lon": team.current_lon,
        "administrative_status": "ACTIVE",
        "availability_status": _sanitize_team_status(team),
        "user_role": user.role,
        "is_leader": is_leader,
        "leader_name": leader_user.full_name if leader_user else None,
        "leader_email": leader_user.email if leader_user else None,
        "total_members": len(members_rows),
        "assigned_incident_id": team.assigned_incident_id,
        "assigned_incident_code": assigned_inc.incident_code if assigned_inc else None,
        "eta_min": team.eta_min,
        "route_distance_km": team.route_distance_km,
        "route_coords": team.route_coords,
        "route_steps": team.route_steps,
        "route_source": team.route_source,
        "updated_at": team.updated_at.isoformat() if team.updated_at else None,
    }


@router.patch("/team/availability")
def update_my_team_availability(
    req: UpdateAvailabilityRequest,
    user: User = Depends(_require_ops),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    team, is_leader = _resolve_team_for_ops(db, user)
    if user.role == "EMERGENCY_TEAM" and not is_leader:
        raise HTTPException(
            status_code=403,
            detail="Only the designated Team Leader may update team availability status.",
        )

    prev = _sanitize_team_status(team)
    team.status = req.availability_status
    if req.availability_status == "AVAILABLE":
        team.current_lat = team.station_lat
        team.current_lon = team.station_lon
        team.eta_min = None
    team.updated_at = datetime.now(UTC)

    record_audit_log(
        db,
        user=user,
        action="TEAM_AVAILABILITY_UPDATE",
        resource_type="emergency_team",
        resource_id=str(team.id),
        previous_state={"availability_status": prev},
        new_state={"availability_status": team.status, "note": req.note},
    )
    db.commit()
    db.refresh(team)
    event_broker.publish(
        "INTERVENTION_STATUS",
        {"team_id": team.id, "availability_status": team.status},
        target_roles={"ADMIN", "EMERGENCY_TEAM"},
        target_team_id=team.id,
    )
    return {
        "team_id": team.id,
        "team_code": team.team_code,
        "availability_status": team.status,
        "updated_at": team.updated_at.isoformat(),
    }


@router.get("/team/members")
def list_my_team_members(
    user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    team, _ = _resolve_team_for_ops(db, user)
    rows = db.execute(
        select(TeamMember, User)
        .join(User, TeamMember.user_id == User.id)
        .where(TeamMember.team_id == team.id)
        .order_by(TeamMember.is_leader.desc(), User.full_name.asc())
    ).all()
    return [
        {
            "id": usr.id,
            "full_name": usr.full_name,
            "email": usr.email,
            "phone": usr.phone,
            "role": usr.role,
            "is_leader": bool(tm.is_leader),
            "is_active": bool(usr.is_active),
            "assigned_region": usr.assigned_region or _infer_team_region(team, usr),
            "availability_status": _sanitize_team_status(team),
            "created_at": usr.created_at.isoformat(),
        }
        for tm, usr in rows
    ]


@router.get("/team/dashboard")
def get_team_dashboard_summary(
    period: Literal["24h", "7d", "30d", "all"] = Query(default="all"),
    user: User = Depends(_require_ops),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    team, is_leader = _resolve_team_for_ops(db, user)
    assigned_inc_ids = _team_assigned_incident_ids(db, team)

    interventions = (
        db.execute(select(Intervention).where(Intervention.team_id == team.id)).scalars().all()
    )
    assigned_incidents = (
        db.execute(select(Incident).where(Incident.id.in_(assigned_inc_ids))).scalars().all()
        if assigned_inc_ids
        else []
    )
    ongoing_assignments = sum(
        1 for iv in interventions if iv.status not in {"COMPLETED", "CANCELLED"}
    )
    critical_assigned = sum(1 for inc in assigned_incidents if inc.severity == "CRITICAL")

    sent_alerts = (
        db.execute(select(AlertLog).where(AlertLog.status == "SENT")).scalars().all()
    )
    relevant_alerts = [
        a
        for a in sent_alerts
        if (a.incident_id in assigned_inc_ids) or (a.zone_id == team.team_code)
    ]
    unack_relevant = sum(
        1 for a in relevant_alerts if not bool(a.acknowledged) and not bool(a.resolved)
    )
    crit_unack_relevant = sum(
        1
        for a in relevant_alerts
        if not bool(a.acknowledged)
        and not bool(a.resolved)
        and a.severity in {"CRITICAL", "HIGH"}
    )

    members_rows = db.execute(
        select(TeamMember, User)
        .join(User, TeamMember.user_id == User.id)
        .where(TeamMember.team_id == team.id)
    ).all()
    leader_user = next((u for tm, u in members_rows if tm.is_leader), None)

    team_reports = (
        db.execute(select(FieldReport).where(FieldReport.team_id == team.id)).scalars().all()
    )
    pending_reports = sum(
        1 for r in team_reports if r.review_status in {"PENDING", "UNDER_REVIEW"}
    )
    reviewed_reports = sum(1 for r in team_reports if r.review_status == "REVIEWED")

    # Graph 1: Thermal Activity of Assigned Incidents
    since_dt: datetime | None = None
    now_dt = datetime.now(UTC)
    if period == "24h":
        since_dt = now_dt - timedelta(hours=24)
    elif period == "7d":
        since_dt = now_dt - timedelta(days=7)
    elif period == "30d":
        since_dt = now_dt - timedelta(days=30)

    thermal_series: list[dict[str, Any]] = []
    latest_thermal_ts: datetime | None = None
    if assigned_inc_ids:
        det_stmt = select(ThermalDetection).where(ThermalDetection.incident_id.in_(assigned_inc_ids))
        if since_dt is not None:
            det_stmt = det_stmt.where(ThermalDetection.acq_time >= since_dt)
        det_rows = (
            db.execute(det_stmt.order_by(ThermalDetection.acq_time.asc())).scalars().all()
        )
        inc_lookup = {inc.id: inc for inc in assigned_incidents}
        grouped: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        sources_by_inc: dict[int, set[str]] = defaultdict(set)
        for d in det_rows:
            if d.incident_id is None:
                continue
            bucket = (
                d.acq_time.strftime("%Y-%m-%d %H:00")
                if period == "24h"
                else d.acq_time.strftime("%Y-%m-%d")
            )
            grouped[d.incident_id][bucket] += 1
            sources_by_inc[d.incident_id].add(d.source)
            if latest_thermal_ts is None or d.acq_time > latest_thermal_ts:
                latest_thermal_ts = d.acq_time

        for inc_id, buckets in grouped.items():
            inc = inc_lookup.get(inc_id)
            thermal_series.append(
                {
                    "incident_id": inc_id,
                    "incident_code": inc.incident_code if inc else f"INC-{inc_id}",
                    "incident_name": inc.name if inc else f"Incident {inc_id}",
                    "sources": sorted(sources_by_inc[inc_id]),
                    "points": [{"timestamp": ts, "count": cnt} for ts, cnt in sorted(buckets.items())],
                }
            )

    # Graph 2: Team Intervention History (from InterventionHistory rows, never reconstructed)
    iv_ids = [iv.id for iv in interventions]
    history_series: list[dict[str, Any]] = []
    latest_iv_ts: datetime | None = None
    if iv_ids:
        hist_stmt = select(InterventionHistory).where(InterventionHistory.intervention_id.in_(iv_ids))
        if since_dt is not None:
            hist_stmt = hist_stmt.where(InterventionHistory.created_at >= since_dt)
        hist_rows = (
            db.execute(hist_stmt.order_by(InterventionHistory.created_at.asc())).scalars().all()
        )
        day_buckets: dict[str, dict[str, int]] = defaultdict(
            lambda: {"new_records": 0, "completed_records": 0, "other_updates": 0}
        )
        for h in hist_rows:
            day = h.created_at.strftime("%Y-%m-%d")
            if h.new_status == "ASSIGNED":
                day_buckets[day]["new_records"] += 1
            elif h.new_status == "COMPLETED":
                day_buckets[day]["completed_records"] += 1
            else:
                day_buckets[day]["other_updates"] += 1
            if latest_iv_ts is None or h.created_at > latest_iv_ts:
                latest_iv_ts = h.created_at

        history_series = [
            {"date": day, **vals} for day, vals in sorted(day_buckets.items())
        ]

    return {
        "team_id": team.id,
        "team_code": team.team_code,
        "team_name": team.name,
        "region": _infer_team_region(team, user),
        "is_leader": is_leader,
        "kpis": {
            "assigned_incidents_count": len(assigned_inc_ids),
            "ongoing_assignments_count": ongoing_assignments,
            "critical_assigned_incidents_count": critical_assigned,
            "unacknowledged_relevant_alerts": unack_relevant,
            "critical_unacknowledged_alerts": crit_unack_relevant,
            "total_members": len(members_rows),
            "availability_status": _sanitize_team_status(team),
            "has_leader": leader_user is not None,
            "leader_name": leader_user.full_name if leader_user else None,
            "total_reports": len(team_reports),
            "pending_review_reports": pending_reports,
            "reviewed_reports": reviewed_reports,
        },
        "thermal_activity": {
            "period": period,
            "latest_update": latest_thermal_ts.isoformat() if latest_thermal_ts else None,
            "series": thermal_series,
        },
        "intervention_history": {
            "period": period,
            "latest_update": latest_iv_ts.isoformat() if latest_iv_ts else None,
            "series": history_series,
        },
    }


@router.get("/team/incidents")
def list_team_assigned_incidents(
    user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    team, _ = _resolve_team_for_ops(db, user)
    interventions = (
        db.execute(
            select(Intervention)
            .where(Intervention.team_id == team.id)
            .order_by(Intervention.id.desc())
        )
        .scalars()
        .all()
    )
    latest_iv_by_inc: dict[int, Intervention] = {}
    for iv in interventions:
        if iv.incident_id not in latest_iv_by_inc:
            latest_iv_by_inc[iv.incident_id] = iv

    inc_ids = set(latest_iv_by_inc.keys())
    if team.assigned_incident_id is not None:
        inc_ids.add(team.assigned_incident_id)
    if not inc_ids:
        return []

    incs = (
        db.execute(
            select(Incident)
            .where(Incident.id.in_(inc_ids))
            .order_by(Incident.total_frp_mw.desc(), Incident.id.asc())
        )
        .scalars()
        .all()
    )
    out: list[dict[str, Any]] = []
    for inc in incs:
        iv = latest_iv_by_inc.get(inc.id)
        base = _incident_to_out(inc).model_dump()
        base["region"] = _infer_region_label(inc)
        base["classification"] = _infer_classification_label(inc)
        base["intervention_id"] = iv.id if iv else None
        base["intervention_status"] = iv.status if iv else ("ASSIGNED" if team.assigned_incident_id == inc.id else None)
        base["assigned_at"] = iv.created_at.isoformat() if iv else None
        base["intervention_updated_at"] = (
            iv.updated_at.isoformat() if iv else inc.updated_at.isoformat()
        )
        base["assigned_team_code"] = team.team_code
        base["assigned_team_name"] = team.name
        out.append(base)
    return out


@router.get("/team/incidents/{incident_id}/detail")
def get_team_incident_detail(
    incident_id: int,
    user: User = Depends(_require_ops),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    team, is_leader = _resolve_team_for_ops(db, user)

    snaps = (
        db.execute(
            select(IncidentSnapshot)
            .where(IncidentSnapshot.incident_id == inc.id)
            .order_by(IncidentSnapshot.window_start.asc())
        )
        .scalars()
        .all()
    )
    latest_snap = snaps[-1] if snaps else None

    detections = (
        db.execute(
            select(ThermalDetection)
            .where(ThermalDetection.incident_id == inc.id)
            .order_by(ThermalDetection.acq_time.asc(), ThermalDetection.id.asc())
        )
        .scalars()
        .all()
    )

    by_sat: dict[str, int] = defaultdict(int)
    by_conf: dict[str, int] = defaultdict(int)
    by_window: dict[str, int] = defaultdict(int)
    frp_points: list[dict[str, Any]] = []
    obs_rows: list[dict[str, Any]] = []

    for d in detections:
        sat = d.satellite or "Unknown"
        conf = (d.confidence_level or "unknown").lower()
        by_sat[sat] += 1
        by_conf[conf] += 1
        by_window[d.acq_time.strftime("%Y-%m-%d %H:00")] += 1
        if d.frp_mw is not None:
            frp_points.append(
                {
                    "observation_id": d.detection_id,
                    "timestamp": d.acq_time.isoformat(),
                    "frp_mw": round(float(d.frp_mw), 2),
                    "satellite": sat,
                }
            )
        obs_rows.append(
            {
                "id": d.id,
                "detection_id": d.detection_id,
                "satellite": d.satellite,
                "instrument": _derive_instrument(d.satellite),
                "acq_time": d.acq_time.isoformat(),
                "frp_mw": d.frp_mw,
                "confidence_raw": d.confidence_raw,
                "confidence_level": d.confidence_level,
                "confidence_pct": d.confidence_pct,
                "classification": d.classification,
                "latitude": d.latitude,
                "longitude": d.longitude,
            }
        )

    # Team assignment & intervention history for this incident (strictly scoped to caller's team unless Admin)
    iv_stmt = select(Intervention).where(Intervention.incident_id == inc.id)
    if user.role == "EMERGENCY_TEAM":
        iv_stmt = iv_stmt.where(Intervention.team_id == team.id)
    interventions = db.execute(iv_stmt.order_by(Intervention.id.desc())).scalars().all()
    iv_ids = [iv.id for iv in interventions]
    iv_hist = (
        db.execute(
            select(InterventionHistory)
            .where(InterventionHistory.intervention_id.in_(iv_ids))
            .order_by(InterventionHistory.created_at.asc())
        )
        .scalars()
        .all()
        if iv_ids
        else []
    )

    # Reports scoped to caller's team + reviewed reports on this incident
    rep_stmt = select(FieldReport).where(FieldReport.incident_id == inc.id)
    if user.role == "EMERGENCY_TEAM":
        rep_stmt = rep_stmt.where(
            (FieldReport.team_id == team.id) | (FieldReport.review_status == "REVIEWED")
        )
    field_reps = db.execute(rep_stmt.order_by(FieldReport.created_at.desc())).scalars().all()
    reviewed_reps = [r for r in field_reps if r.review_status == "REVIEWED"]

    # Reviewed citizen reports ONLY (no unreviewed private reporter data)
    reviewed_citizen = (
        db.execute(
            select(CitizenReport)
            .where(
                CitizenReport.incident_id == inc.id,
                CitizenReport.review_status == "REVIEWED",
            )
            .order_by(CitizenReport.created_at.desc())
        )
        .scalars()
        .all()
    )

    # Historical trace chronological events
    trace_events: list[dict[str, Any]] = [
        {
            "timestamp": inc.first_seen.isoformat(),
            "event_type": "FIRST_DETECTION",
            "title": "Initial Thermal Detection",
            "detail": f"First satellite thermal observation logged for {inc.incident_code}.",
        }
    ]
    for s in snaps:
        trace_events.append(
            {
                "timestamp": s.window_end.isoformat(),
                "event_type": "SNAPSHOT",
                "title": f"Footprint Snapshot ({s.trend})",
                "detail": (
                    f"Est. area {s.area_km2:.2f} km², {s.detection_count} detections, "
                    f"max {s.max_frp_mw:.1f} MW."
                ),
            }
        )
    for h in iv_hist:
        trace_events.append(
            {
                "timestamp": h.created_at.isoformat(),
                "event_type": "INTERVENTION_UPDATE",
                "title": f"Intervention Status: {h.new_status}",
                "detail": h.comment or f"Transition from {h.previous_status or 'NEW'} to {h.new_status}.",
            }
        )
    for r in field_reps:
        trace_events.append(
            {
                "timestamp": r.created_at.isoformat(),
                "event_type": "FIELD_REPORT",
                "title": f"Field Report ({r.category})",
                "detail": r.description,
            }
        )
    audits = (
        db.execute(
            select(AuditLog)
            .where(
                AuditLog.resource_type == "incident",
                AuditLog.resource_id == str(inc.id),
            )
            .order_by(AuditLog.created_at.asc())
        )
        .scalars()
        .all()
    )
    for a in audits:
        trace_events.append(
            {
                "timestamp": a.created_at.isoformat(),
                "event_type": "STATUS_CHANGE",
                "title": a.action.replace("_", " ").title(),
                "detail": f"Recorded update: {a.new_state or a.details}",
            }
        )
    trace_events.sort(key=lambda x: x["timestamp"])

    # Protected zones & environmental spread
    _, projections, threats = compute_incident_spread_and_threats(db, inc)
    geofence_map = {
        gf.zone_id: gf
        for gf in db.execute(select(Geofence)).scalars().all()
    }

    # Nearest WindTerrainGrid historical observations for this incident
    grid_points = db.execute(
        select(WindTerrainGrid.grid_id, WindTerrainGrid.latitude, WindTerrainGrid.longitude).distinct()
    ).all()
    nearest_grid_id: str | None = None
    best_dist = float("inf")
    for gid, glat, glon in grid_points:
        dist = (glat - inc.centroid_lat) ** 2 + (glon - inc.centroid_lon) ** 2
        if dist < best_dist:
            best_dist = dist
            nearest_grid_id = gid

    env_history: list[dict[str, Any]] = []
    if nearest_grid_id:
        grid_rows = (
            db.execute(
                select(WindTerrainGrid)
                .where(WindTerrainGrid.grid_id == nearest_grid_id)
                .order_by(WindTerrainGrid.timestamp.desc())
                .limit(48)
            )
            .scalars()
            .all()
        )
        for g in reversed(grid_rows):
            env_history.append(
                {
                    "timestamp": g.timestamp.isoformat(),
                    "grid_id": g.grid_id,
                    "wind_speed_kmh": g.wind_speed_kmh,
                    "wind_bearing_deg": g.wind_bearing_deg,
                    "terrain_slope_deg": g.terrain_slope_deg,
                    "fuel_dryness_index": g.fuel_dryness_index,
                    "temperature_c": None,
                    "relative_humidity_pct": None,
                    "precipitation_mm": None,
                    "land_cover": None,
                }
            )

    live_weather: dict[str, Any] | None = None
    try:
        live_weather = get_live_wind(lat=inc.centroid_lat, lon=inc.centroid_lon)
    except HTTPException:
        live_weather = None

    # Sanitized UAV recon (strictly NO waypoints, lat/lon, depots, battery, head/crosswind, ground_speed)
    missions = (
        db.execute(
            select(UavMission)
            .where(UavMission.incident_id == inc.id)
            .order_by(UavMission.id.desc())
        )
        .scalars()
        .all()
    )
    sanitized_missions = [
        {
            "id": m.id,
            "mission_code": m.mission_code,
            "status": m.status,
            "coverage_summary": f"{m.coverage_type} ({m.achieved_coverage_pct:.0f}% simulated coverage)",
            "reviewed_findings": (
                f"Simulated reconnaissance {m.status.lower()}; perimeter assessment {m.feasibility_status}."
            ),
            "review_timestamp": m.updated_at.isoformat() if m.updated_at else m.created_at.isoformat(),
            "simulation_disclaimer": (
                "SIMULATED UAV reconnaissance advisory (aerial flight telemetry simulated)."
            ),
        }
        for m in missions
    ]

    alerts = (
        db.execute(
            select(AlertLog)
            .where(AlertLog.incident_id == inc.id, AlertLog.status == "SENT")
            .order_by(AlertLog.created_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    sanitized_advisories = [
        {
            "id": a.id,
            "severity": a.severity,
            "summary": f"Sanitized simulated reconnaissance advisory for {a.incident_code}.",
            "acknowledged": bool(a.acknowledged),
            "suppressed_count": int(getattr(a, "suppressed_count", 0) or 0),
            "created_at": a.created_at.isoformat(),
        }
        for a in alerts
        if a.alert_type == "UAV_DISPATCH"
    ]

    assigned_team_name = team.name if (interventions or team.assigned_incident_id == inc.id) else None

    return {
        "overview": {
            **_incident_to_out(inc).model_dump(),
            "region": _infer_region_label(inc),
            "classification": _infer_classification_label(inc),
            "thermal_trend": latest_snap.trend if latest_snap else "ACTIVE",
            "assigned_team_code": team.team_code if assigned_team_name else None,
            "assigned_team_name": assigned_team_name,
            "current_intervention_status": interventions[0].status if interventions else None,
            "latest_reviewed_update": (
                {
                    "category": reviewed_reps[0].category,
                    "description": reviewed_reps[0].description,
                    "created_at": reviewed_reps[0].created_at.isoformat(),
                }
                if reviewed_reps
                else None
            ),
            "is_team_leader": is_leader,
        },
        "thermal": {
            "observations": obs_rows,
            "frp_observations": frp_points,
            "detections_over_time": [
                {"window": k, "count": v} for k, v in sorted(by_window.items())
            ],
            "by_satellite": [{"satellite": k, "count": v} for k, v in sorted(by_sat.items())],
            "by_confidence": [{"confidence": k, "count": v} for k, v in sorted(by_conf.items())],
        },
        "historical_trace": {
            "events": trace_events,
            "snapshots": [
                {
                    "id": s.id,
                    "window_start": s.window_start.isoformat(),
                    "window_end": s.window_end.isoformat(),
                    "area_km2": s.area_km2,
                    "detection_count": s.detection_count,
                    "total_frp_mw": s.total_frp_mw,
                    "max_frp_mw": s.max_frp_mw,
                    "trend": s.trend,
                    "geometry": mapping(s.footprint_geom),
                }
                for s in snaps
            ],
        },
        "environmental": {
            "current_observation": live_weather,
            "historical_grid": env_history,
            "latest_projection_context": (
                {
                    "wind_speed_kmh": projections[0].wind_speed_kmh,
                    "wind_bearing_deg": projections[0].wind_bearing_deg,
                    "terrain_slope_deg": projections[0].terrain_slope_deg,
                    "fuel_dryness_index": projections[0].fuel_dryness_index,
                    "reference_time": projections[0].reference_time.isoformat(),
                }
                if projections
                else None
            ),
            "unavailable_fields": [
                "historical_relative_humidity",
                "historical_precipitation",
                "land_cover",
            ],
        },
        "protected_zones": [
            {
                "zone_id": t.zone_id,
                "zone_name": t.zone_name,
                "zone_type": (
                    geofence_map[t.zone_id].category if t.zone_id in geofence_map else "Protected Area"
                ),
                "priority": t.priority,
                "intersects_now": bool(t.intersects_now),
                "intersects_1h": bool(t.intersects_1h),
                "intersects_3h": bool(t.intersects_3h),
                "intersects_6h": bool(t.intersects_6h),
                "distance_km": t.distance_km,
                "eti_hours": t.eti_hours,
                "assessment_status": (
                    "IMPACTING"
                    if t.intersects_now
                    else "AT_RISK"
                    if t.eti_hours is not None
                    else "OUTSIDE_PROJECTED_PATH"
                ),
                "computed_at": t.computed_at.isoformat(),
            }
            for t in threats
        ],
        "sanitized_uav_recon": {
            "simulations": sanitized_missions,
            "advisories": sanitized_advisories,
        },
        "related_alerts": [
            {
                "id": a.id,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "message": (
                    f"[SIMULATED RECON] Advisory for {a.incident_code} (details restricted)."
                    if a.alert_type == "UAV_DISPATCH"
                    else a.message
                ),
                "acknowledged": bool(a.acknowledged),
                "resolved": bool(a.resolved),
                "created_at": a.created_at.isoformat(),
            }
            for a in alerts
        ],
        "field_reports": [_field_report_to_out(db, r).model_dump() for r in field_reps],
        "reviewed_citizen_reports": [
            {
                "id": c.id,
                "category": c.category,
                "confirms_fire": bool(c.confirms_fire),
                "note": c.note,
                "review_status": c.review_status,
                "admin_feedback": c.admin_feedback,
                "created_at": c.created_at.isoformat(),
            }
            for c in reviewed_citizen
        ],
    }


@router.get("/team/history")
def get_team_history(
    user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> dict[str, Any]:
    team, _ = _resolve_team_for_ops(db, user)
    interventions = (
        db.execute(select(Intervention).where(Intervention.team_id == team.id)).scalars().all()
    )
    iv_map = {iv.id: iv for iv in interventions}
    hist_rows = (
        db.execute(
            select(InterventionHistory)
            .where(InterventionHistory.intervention_id.in_(list(iv_map.keys())))
            .order_by(InterventionHistory.created_at.desc())
        )
        .scalars()
        .all()
        if iv_map
        else []
    )
    reports = (
        db.execute(
            select(FieldReport)
            .where(FieldReport.team_id == team.id)
            .order_by(FieldReport.created_at.desc())
        )
        .scalars()
        .all()
    )
    team_audits = (
        db.execute(
            select(AuditLog)
            .where(
                AuditLog.resource_type == "emergency_team",
                AuditLog.resource_id == str(team.id),
            )
            .order_by(AuditLog.created_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    return {
        "intervention_records": [
            {
                "id": h.id,
                "intervention_id": h.intervention_id,
                "incident_id": iv_map[h.intervention_id].incident_id if h.intervention_id in iv_map else None,
                "previous_status": h.previous_status,
                "new_status": h.new_status,
                "comment": h.comment,
                "created_at": h.created_at.isoformat(),
            }
            for h in hist_rows
        ],
        "reports": [_field_report_to_out(db, r).model_dump() for r in reports],
        "administrative_updates": [
            {
                "id": a.id,
                "action": a.action,
                "user_email": a.user_email,
                "previous_state": a.previous_state,
                "new_state": a.new_state,
                "created_at": a.created_at.isoformat(),
            }
            for a in team_audits
        ],
    }


@router.get("/team/analytics")
def get_team_analytics(
    user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> dict[str, Any]:
    team, _ = _resolve_team_for_ops(db, user)
    interventions = (
        db.execute(select(Intervention).where(Intervention.team_id == team.id)).scalars().all()
    )
    iv_ids = [iv.id for iv in interventions]
    hist_rows = (
        db.execute(
            select(InterventionHistory)
            .where(InterventionHistory.intervention_id.in_(iv_ids))
            .order_by(InterventionHistory.created_at.asc())
        )
        .scalars()
        .all()
        if iv_ids
        else []
    )
    iv_by_date: dict[str, int] = defaultdict(int)
    for h in hist_rows:
        iv_by_date[h.created_at.strftime("%Y-%m-%d")] += 1

    reports = (
        db.execute(
            select(FieldReport)
            .where(FieldReport.team_id == team.id)
            .order_by(FieldReport.created_at.asc())
        )
        .scalars()
        .all()
    )
    rep_by_date: dict[str, int] = defaultdict(int)
    rep_by_status: dict[str, int] = defaultdict(int)
    for r in reports:
        rep_by_date[r.created_at.strftime("%Y-%m-%d")] += 1
        rep_by_status[r.review_status] += 1

    members_rows = db.execute(
        select(TeamMember, User)
        .join(User, TeamMember.user_id == User.id)
        .where(TeamMember.team_id == team.id)
    ).all()
    leaders = sum(1 for tm, _ in members_rows if tm.is_leader)
    regulars = sum(1 for tm, _ in members_rows if not tm.is_leader)
    active_m = sum(1 for _, u in members_rows if u.is_active)

    return {
        "interventions_over_time": [
            {"date": k, "count": v} for k, v in sorted(iv_by_date.items())
        ],
        "reports_over_time": [
            {"date": k, "count": v} for k, v in sorted(rep_by_date.items())
        ],
        "reports_by_review_status": [
            {"status": k, "count": v} for k, v in sorted(rep_by_status.items())
        ],
        "membership_distribution": {
            "total": len(members_rows),
            "leaders": leaders,
            "members": regulars,
            "active": active_m,
            "inactive": len(members_rows) - active_m,
        },
    }


@router.get("/field-reports/team", response_model=list[FieldReportOut])
def list_team_field_reports(
    review_status: str | None = Query(default=None),
    incident_id: int | None = Query(default=None),
    user: User = Depends(_require_ops),
    db: Session = Depends(get_db),
) -> list[FieldReportOut]:
    team, _ = _resolve_team_for_ops(db, user)
    stmt = select(FieldReport).where(FieldReport.team_id == team.id)
    if review_status:
        stmt = stmt.where(FieldReport.review_status == review_status.upper())
    if incident_id is not None:
        stmt = stmt.where(FieldReport.incident_id == incident_id)
    rows = db.execute(stmt.order_by(FieldReport.id.desc())).scalars().all()
    return [_field_report_to_out(db, r) for r in rows]


@router.post("/field-reports", response_model=FieldReportOut, status_code=status.HTTP_201_CREATED)
def create_direct_field_report(
    req: CreateDirectFieldReportRequest,
    user: User = Depends(_require_ops),
    db: Session = Depends(get_db),
) -> FieldReportOut:
    team, _ = _resolve_team_for_ops(db, user)
    inc = db.get(Incident, req.incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    assigned_ids = _team_assigned_incident_ids(db, team)
    iv: Intervention | None = None
    if req.intervention_id is not None:
        iv = db.get(Intervention, req.intervention_id)
        if iv is None:
            raise HTTPException(status_code=404, detail="Intervention not found")
        if user.role == "EMERGENCY_TEAM" and iv.team_id != team.id:
            raise HTTPException(status_code=403, detail="Unauthorized for this intervention")
    elif user.role == "EMERGENCY_TEAM" and inc.id not in assigned_ids:
        raise HTTPException(
            status_code=403,
            detail="Your team has no assignment for this incident. Submit an intervention request first.",
        )

    if not req.save_as_draft:
        cutoff = datetime.now(UTC) - timedelta(seconds=120)
        dup = db.execute(
            select(FieldReport).where(
                FieldReport.author_user_id == user.id,
                FieldReport.incident_id == inc.id,
                FieldReport.category == req.category.strip(),
                FieldReport.description == req.description.strip(),
                FieldReport.created_at >= cutoff,
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(
                status_code=409,
                detail="Duplicate report detected. Please wait or edit your previous submission.",
            )

    rep = FieldReport(
        incident_id=inc.id,
        intervention_id=iv.id if iv else None,
        team_id=team.id,
        author_user_id=user.id,
        title=req.title.strip() if req.title else None,
        category=req.category.strip(),
        description=req.description.strip(),
        observed_at=req.observed_at or datetime.now(UTC),
        notes=req.notes,
        review_status="DRAFT" if req.save_as_draft else "PENDING",
    )
    db.add(rep)
    db.flush()
    record_audit_log(
        db,
        user=user,
        action="FIELD_REPORT_DRAFT" if req.save_as_draft else "FIELD_REPORT_SUBMIT",
        resource_type="field_report",
        resource_id=str(rep.id),
    )
    db.commit()
    db.refresh(rep)
    return _field_report_to_out(db, rep)


@router.patch("/field-reports/{report_id}", response_model=FieldReportOut)
def update_or_review_field_report(
    report_id: int,
    req: UpdateFieldReportRequest,
    user: User = Depends(_require_ops),
    db: Session = Depends(get_db),
) -> FieldReportOut:
    rep = db.get(FieldReport, report_id)
    if rep is None:
        raise HTTPException(status_code=404, detail="Field report not found")

    team, is_leader = _resolve_team_for_ops(db, user)
    if user.role == "EMERGENCY_TEAM" and rep.team_id != team.id:
        raise HTTPException(status_code=403, detail="Unauthorized for another team's report")

    if req.review_status is not None:
        if user.role == "EMERGENCY_TEAM" and not is_leader:
            raise HTTPException(
                status_code=403,
                detail="Only Admin or designated Team Leader may review team reports.",
            )
        prev_status = rep.review_status
        rep.review_status = req.review_status
        if req.admin_feedback is not None:
            rep.admin_feedback = req.admin_feedback
        record_audit_log(
            db,
            user=user,
            action="FIELD_REPORT_TEAM_REVIEW",
            resource_type="field_report",
            resource_id=str(rep.id),
            previous_state={"review_status": prev_status},
            new_state={"review_status": rep.review_status},
        )
    else:
        if rep.author_user_id != user.id and user.role != "ADMIN" and not is_leader:
            raise HTTPException(status_code=403, detail="Only the author or leader can edit this report")
        if rep.review_status == "REVIEWED":
            raise HTTPException(status_code=409, detail="Reviewed reports cannot be modified")
        if req.title is not None:
            rep.title = req.title.strip() or None
        if req.category is not None:
            rep.category = req.category.strip()
        if req.description is not None:
            rep.description = req.description.strip()
        if req.notes is not None:
            rep.notes = req.notes
        if req.submit and rep.review_status in {"DRAFT", "REVISION_REQUESTED"}:
            rep.review_status = "PENDING"
        record_audit_log(
            db,
            user=user,
            action="FIELD_REPORT_UPDATE",
            resource_type="field_report",
            resource_id=str(rep.id),
        )

    db.commit()
    db.refresh(rep)
    return _field_report_to_out(db, rep)
