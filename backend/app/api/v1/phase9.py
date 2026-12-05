from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.phase2 import _incident_to_out
from app.core.geo import haversine_km
from app.core.routing import apply_road_route_to_team, clear_team_route, compute_road_route
from app.core.security import get_current_user, require_roles
from app.db.session import get_db
from app.engines.alerts import emit_operational_alert
from app.models import (
    AlertLog,
    CitizenReport,
    EmergencyTeam,
    Incident,
    ThreatAssessment,
    UavDepot,
    UavMission,
)
from app.schemas.phase2 import IncidentOut
from app.schemas.phase9 import (
    CitizenReportOut,
    CitizenReportRequest,
    DashboardSummaryOut,
    EmergencyTeamOut,
    LifecycleUpdateRequest,
    TeamDispatchRequest,
    TeamRouteOut,
    TeamStatusRequest,
)

router = APIRouter(tags=["phase9-operations"])
_require_admin = require_roles("ADMIN")
_require_ops = require_roles("ADMIN", "EMERGENCY_TEAM")

_DEFAULT_TEAMS = [
    ("TEAM-TIZI-01", "Tizi Ouzou Civil Protection Unit 1", 36.7169, 4.0497),
    ("TEAM-TARF-02", "El Tarf Forestry Rapid Response", 36.7672, 8.3138),
    ("TEAM-BEJAIA-03", "Bejaia Coastal Ground Brigade", 36.7509, 5.0567),
]


def _ensure_default_teams(db: Session) -> None:
    existing = db.execute(select(func.count(EmergencyTeam.id))).scalar() or 0
    if existing > 0:
        return
    for code, name, lat, lon in _DEFAULT_TEAMS:
        db.add(
            EmergencyTeam(
                team_code=code,
                name=name,
                station_lat=lat,
                station_lon=lon,
                current_lat=lat,
                current_lon=lon,
                status="AVAILABLE",
                needs_support=False,
            )
        )
    db.commit()


def _sanitize_team_availability(team: EmergencyTeam) -> str:
    if team.status == "CONTAINED":
        return "ON_SCENE" if team.assigned_incident_id is not None else "AVAILABLE"
    return team.status


def _team_to_out(db: Session, team: EmergencyTeam) -> EmergencyTeamOut:
    inc_code = None
    sanitized_status = _sanitize_team_availability(team)
    if team.assigned_incident_id is not None:
        inc = db.get(Incident, team.assigned_incident_id)
        if inc is not None:
            inc_code = inc.incident_code
            if sanitized_status != "AVAILABLE" and not team.route_coords:
                apply_road_route_to_team(
                    team, inc, start_lat=team.station_lat, start_lon=team.station_lon
                )
                db.commit()
    return EmergencyTeamOut(
        id=team.id,
        team_code=team.team_code,
        name=team.name,
        station_lat=team.station_lat,
        station_lon=team.station_lon,
        current_lat=team.current_lat,
        current_lon=team.current_lon,
        status=sanitized_status,
        needs_support=bool(team.needs_support),
        assigned_incident_id=team.assigned_incident_id,
        assigned_incident_code=inc_code,
        eta_min=team.eta_min,
        route_coords=team.route_coords,
        route_distance_km=team.route_distance_km,
        route_steps=team.route_steps,
        route_source=team.route_source,
        updated_at=team.updated_at,
    )


@router.post(
    "/incidents/{incident_id}/lifecycle",
    response_model=IncidentOut,
    dependencies=[Depends(_require_admin)],
)
def update_incident_lifecycle(
    incident_id: int, req: LifecycleUpdateRequest, db: Session = Depends(get_db)
) -> IncidentOut:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    inc.lifecycle_state = req.lifecycle_state
    if req.lifecycle_state in {"CLOSED", "FALSE_ALARM"}:
        inc.status = req.lifecycle_state
    else:
        inc.status = "ACTIVE"
    db.commit()
    db.refresh(inc)
    return _incident_to_out(inc)


@router.post(
    "/incidents/{incident_id}/citizen-report",
    response_model=CitizenReportOut,
    dependencies=[Depends(get_current_user)],
)
def submit_citizen_report(
    incident_id: int, req: CitizenReportRequest, db: Session = Depends(get_db)
) -> CitizenReportOut:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    report = CitizenReport(
        incident_id=inc.id,
        confirms_fire=req.confirms_fire,
        note=req.note,
        reporter_lat=req.reporter_lat,
        reporter_lon=req.reporter_lon,
    )
    db.add(report)
    if req.confirms_fire:
        inc.citizen_yes_count = int(inc.citizen_yes_count or 0) + 1
        # Citizen reports support verification (>= 2 confirmations promote DETECTED)
        if inc.citizen_yes_count >= 2 and (inc.lifecycle_state or "DETECTED") in {
            "DETECTED",
            "UNDER_VERIFICATION",
        }:
            inc.lifecycle_state = "CONFIRMED"
        elif (inc.lifecycle_state or "DETECTED") == "DETECTED":
            inc.lifecycle_state = "UNDER_VERIFICATION"
    else:
        inc.citizen_no_count = int(inc.citizen_no_count or 0) + 1

    db.commit()
    db.refresh(report)
    db.refresh(inc)
    return CitizenReportOut(
        id=report.id,
        incident_id=inc.id,
        confirms_fire=report.confirms_fire,
        note=report.note,
        citizen_yes_count=inc.citizen_yes_count,
        citizen_no_count=inc.citizen_no_count,
        lifecycle_state=inc.lifecycle_state,
        created_at=report.created_at,
    )


@router.get(
    "/teams",
    response_model=list[EmergencyTeamOut],
    dependencies=[Depends(_require_ops)],
)
def list_teams(db: Session = Depends(get_db)) -> list[EmergencyTeamOut]:
    _ensure_default_teams(db)
    rows = db.execute(select(EmergencyTeam).order_by(EmergencyTeam.id.asc())).scalars().all()
    return [_team_to_out(db, row) for row in rows]


def _execute_team_dispatch(
    db: Session, team: EmergencyTeam, inc: Incident
) -> EmergencyTeamOut:
    """Assign a ground unit to an incident with shortest OSRM road route and dispatch alert."""
    route = apply_road_route_to_team(team, inc)
    dist_km = route.distance_km
    eta_min = route.duration_min
    team.assigned_incident_id = inc.id
    team.status = "EN_ROUTE"
    team.needs_support = False
    team.updated_at = datetime.now(UTC)

    if (inc.lifecycle_state or "DETECTED") in {"DETECTED", "UNDER_VERIFICATION", "CONFIRMED"}:
        inc.lifecycle_state = "TEAM_ASSIGNED"

    # Independent operational alert channel (does NOT interfere with UAV_DISPATCH)
    emit_operational_alert(
        db,
        incident=inc,
        alert_type="TEAM_DISPATCH",
        zone_key=team.team_code,
        severity=inc.severity,
        message=(
            f"Ground team {team.team_code} ({team.name}) dispatched via road to {inc.incident_code} "
            f"(ETA {eta_min:.0f} min, {dist_km:.1f} km)."
        ),
        details={
            "team_code": team.team_code,
            "eta_min": eta_min,
            "distance_km": round(dist_km, 2),
            "route_source": route.source,
        },
    )
    db.commit()
    db.refresh(team)
    return _team_to_out(db, team)


@router.post(
    "/teams/{team_id}/dispatch",
    response_model=EmergencyTeamOut,
    dependencies=[Depends(_require_admin)],
)
def dispatch_team(
    team_id: int, req: TeamDispatchRequest, db: Session = Depends(get_db)
) -> EmergencyTeamOut:
    _ensure_default_teams(db)
    team = db.get(EmergencyTeam, team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Emergency team not found")
    inc = db.get(Incident, req.incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return _execute_team_dispatch(db, team, inc)


@router.post(
    "/incidents/{incident_id}/dispatch-nearest",
    response_model=EmergencyTeamOut,
    dependencies=[Depends(_require_admin)],
)
def dispatch_nearest_team(
    incident_id: int, db: Session = Depends(get_db)
) -> EmergencyTeamOut:
    """Select and dispatch the closest available ground unit by shortest road route."""
    _ensure_default_teams(db)
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    available = (
        db.execute(
            select(EmergencyTeam)
            .where(EmergencyTeam.status == "AVAILABLE")
            .order_by(EmergencyTeam.id.asc())
        )
        .scalars()
        .all()
    )
    if not available:
        raise HTTPException(status_code=409, detail="No available emergency teams to dispatch")

    ranked = sorted(
        available,
        key=lambda tm: haversine_km(tm.current_lat, tm.current_lon, inc.centroid_lat, inc.centroid_lon),
    )
    # Verify actual shortest road distance across top nearby candidates.
    candidates = ranked[:3]
    best_team = min(
        candidates,
        key=lambda tm: compute_road_route(
            tm.current_lat, tm.current_lon, inc.centroid_lat, inc.centroid_lon
        ).distance_km,
    )
    return _execute_team_dispatch(db, best_team, inc)


@router.post(
    "/teams/{team_id}/status",
    response_model=EmergencyTeamOut,
    dependencies=[Depends(_require_ops)],
)
def update_team_status(
    team_id: int, req: TeamStatusRequest, db: Session = Depends(get_db)
) -> EmergencyTeamOut:
    _ensure_default_teams(db)
    team = db.get(EmergencyTeam, team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Emergency team not found")

    if req.current_lat is not None:
        team.current_lat = req.current_lat
    if req.current_lon is not None:
        team.current_lon = req.current_lon
    if req.needs_support is not None:
        team.needs_support = req.needs_support
    team.updated_at = datetime.now(UTC)

    inc = db.get(Incident, team.assigned_incident_id) if team.assigned_incident_id else None
    if req.status == "CONTAINED":
        # CONTAINED is an incident wildfire status, never a team availability status.
        if inc is not None:
            inc.lifecycle_state = "CONTAINED"
        team.status = "AVAILABLE"
        team.assigned_incident_id = None
        team.eta_min = None
        clear_team_route(team)
        team.needs_support = False
        team.current_lat = team.station_lat
        team.current_lon = team.station_lon
    elif req.status == "AVAILABLE":
        team.status = "AVAILABLE"
        team.assigned_incident_id = None
        team.eta_min = None
        clear_team_route(team)
        team.needs_support = False
        team.current_lat = team.station_lat
        team.current_lon = team.station_lon
    else:
        team.status = req.status
        if inc is not None:
            if req.status == "ON_SCENE":
                team.current_lat = inc.centroid_lat
                team.current_lon = inc.centroid_lon
                team.eta_min = 0.0
                inc.lifecycle_state = "ON_SCENE"
            elif req.status == "EN_ROUTE":
                inc.lifecycle_state = "EN_ROUTE"
                if req.current_lat is not None or req.current_lon is not None or not team.route_coords:
                    apply_road_route_to_team(team, inc)
            elif req.status == "RETURNING":
                ret = compute_road_route(
                    team.current_lat, team.current_lon, team.station_lat, team.station_lon
                )
                team.eta_min = ret.duration_min
                team.route_coords = ret.coordinates
                team.route_distance_km = ret.distance_km
                team.route_steps = ret.steps
                team.route_source = ret.source

    if req.needs_support and inc is not None:
        emit_operational_alert(
            db,
            incident=inc,
            alert_type="SUPPORT_REQUEST",
            zone_key=team.team_code,
            severity="CRITICAL",
            message=(
                f"SUPPORT REQUEST from {team.team_code} on {inc.incident_code}: "
                f"additional crew/air support requested."
            ),
            details={"team_code": team.team_code, "status": team.status},
        )

    db.commit()
    db.refresh(team)
    return _team_to_out(db, team)


@router.get(
    "/teams/{team_id}/route",
    response_model=TeamRouteOut,
    dependencies=[Depends(_require_ops)],
)
def get_team_road_route(
    team_id: int,
    incident_id: int | None = None,
    db: Session = Depends(get_db),
) -> TeamRouteOut:
    """Compute or return the OSM road-network route between an emergency team and an incident."""
    team = db.get(EmergencyTeam, team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Emergency team not found")
    target_inc_id = incident_id if incident_id is not None else team.assigned_incident_id
    if target_inc_id is None:
        raise HTTPException(status_code=400, detail="No incident specified or assigned to team")
    inc = db.get(Incident, target_inc_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    if (
        incident_id is None
        and team.route_coords
        and len(team.route_coords) >= 2
        and team.route_source == "osrm"
    ):
        return TeamRouteOut(
            team_id=team.id,
            team_code=team.team_code,
            incident_id=inc.id,
            incident_code=inc.incident_code,
            coordinates=team.route_coords,
            distance_km=float(team.route_distance_km or 0.0),
            duration_min=float(team.eta_min or 0.0),
            steps=list(team.route_steps or []),
            source=team.route_source,
        )

    origin_lat = (
        team.station_lat
        if team.status == "ON_SCENE"
        and abs(team.current_lat - inc.centroid_lat) < 1e-4
        and abs(team.current_lon - inc.centroid_lon) < 1e-4
        else team.current_lat
    )
    origin_lon = (
        team.station_lon
        if team.status == "ON_SCENE"
        and abs(team.current_lat - inc.centroid_lat) < 1e-4
        and abs(team.current_lon - inc.centroid_lon) < 1e-4
        else team.current_lon
    )
    route = compute_road_route(origin_lat, origin_lon, inc.centroid_lat, inc.centroid_lon)
    if incident_id is None and team.assigned_incident_id == inc.id:
        team.eta_min = route.duration_min
        team.route_coords = route.coordinates
        team.route_distance_km = route.distance_km
        team.route_steps = route.steps
        team.route_source = route.source
        db.commit()

    return TeamRouteOut(
        team_id=team.id,
        team_code=team.team_code,
        incident_id=inc.id,
        incident_code=inc.incident_code,
        coordinates=route.coordinates,
        distance_km=route.distance_km,
        duration_min=route.duration_min,
        steps=route.steps,
        source=route.source,
    )


@router.get(
    "/dashboard/summary",
    response_model=DashboardSummaryOut,
    dependencies=[Depends(_require_ops)],
)
def get_dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummaryOut:
    _ensure_default_teams(db)
    incidents = db.execute(select(Incident)).scalars().all()
    active_incidents = sum(1 for i in incidents if i.status == "ACTIVE")
    confirmed_incidents = sum(
        1
        for i in incidents
        if (i.lifecycle_state or "")
        in {"CONFIRMED", "TEAM_ASSIGNED", "EN_ROUTE", "ON_SCENE", "CONTAINED"}
    )
    false_alarms = sum(
        1 for i in incidents if i.status == "FALSE_ALARM" or i.lifecycle_state == "FALSE_ALARM"
    )

    threats = db.execute(select(ThreatAssessment)).scalars().all()
    threatened_zone_ids = {
        t.zone_id for t in threats if t.intersects_now or t.intersects_6h or t.eti_hours is not None
    }

    depots = db.execute(select(UavDepot)).scalars().all()
    missions = db.execute(select(UavMission)).scalars().all()
    active_drones = sum(
        1 for m in missions if m.status in {"ACTIVE", "RUNNING", "DISPATCHED", "RTB"}
    )
    total_depot_slots = sum(int(getattr(d, "available_uavs", 1) or 1) for d in depots) or len(
        depots
    )
    available_drones = max(0, total_depot_slots - active_drones)

    teams = db.execute(select(EmergencyTeam)).scalars().all()
    available_teams = sum(1 for t in teams if t.status == "AVAILABLE")
    deployed_teams = sum(1 for t in teams if t.status in {"EN_ROUTE", "ON_SCENE", "CONTAINED"})

    alerts = db.execute(select(AlertLog)).scalars().all()
    unack_crit = sum(
        1
        for a in alerts
        if a.status == "SENT"
        and not bool(getattr(a, "acknowledged", False))
        and not bool(getattr(a, "resolved", False))
        and a.severity in {"CRITICAL", "HIGH"}
    )
    suppressed_total = sum(
        int(getattr(a, "suppressed_count", 0) or 0) for a in alerts if a.status == "SENT"
    )

    return DashboardSummaryOut(
        active_incidents=active_incidents,
        confirmed_incidents=confirmed_incidents,
        false_alarm_incidents=false_alarms,
        threatened_zones=len(threatened_zone_ids),
        available_drones=available_drones,
        active_drones=active_drones,
        available_teams=available_teams,
        deployed_teams=deployed_teams,
        unacknowledged_critical_alerts=unack_crit,
        total_suppressed_duplicates=suppressed_total,
    )
