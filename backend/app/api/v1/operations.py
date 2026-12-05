from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.realtime import event_broker
from app.core.routing import apply_road_route_to_team, clear_team_route
from app.core.security import get_current_user, get_user_membership, record_audit_log, require_roles
from app.db.session import get_db
from app.engines.alerts import emit_operational_alert
from app.models import (
    AlertLog,
    EmergencyTeam,
    FieldReport,
    Incident,
    Intervention,
    InterventionHistory,
    InterventionRequest,
    Notification,
    TeamMember,
    UavMission,
    User,
)
from app.schemas.phase10 import (
    CreateFieldReportRequest,
    CreateInterventionRequest,
    CreateVoluntaryRequest,
    FieldReportOut,
    InterventionHistoryOut,
    InterventionOut,
    InterventionRequestOut,
    NotificationOut,
    ReviewVoluntaryRequest,
    TeamDroneAlertOut,
    TeamMembershipInfoOut,
    UpdateInterventionStatusRequest,
)

router = APIRouter(tags=["phase10-operations"])
_require_admin = require_roles("ADMIN")
_require_ops = require_roles("ADMIN", "EMERGENCY_TEAM")


def _intervention_to_out(db: Session, iv: Intervention) -> InterventionOut:
    inc = db.get(Incident, iv.incident_id)
    tm = db.get(EmergencyTeam, iv.team_id)
    return InterventionOut(
        id=iv.id,
        incident_id=iv.incident_id,
        incident_code=inc.incident_code if inc else f"INC-{iv.incident_id}",
        incident_name=inc.name if inc else "Unknown Incident",
        incident_severity=inc.severity if inc else "MEDIUM",
        team_id=iv.team_id,
        team_code=tm.team_code if tm else f"TEAM-{iv.team_id}",
        team_name=tm.name if tm else "Unknown Team",
        status=iv.status,
        notes=iv.notes,
        created_at=iv.created_at,
        updated_at=iv.updated_at,
    )


def _request_to_out(db: Session, r: InterventionRequest) -> InterventionRequestOut:
    inc = db.get(Incident, r.incident_id)
    tm = db.get(EmergencyTeam, r.team_id)
    usr = db.get(User, r.requested_by_user_id)
    return InterventionRequestOut(
        id=r.id,
        incident_id=r.incident_id,
        incident_code=inc.incident_code if inc else f"INC-{r.incident_id}",
        team_id=r.team_id,
        team_code=tm.team_code if tm else f"TEAM-{r.team_id}",
        team_name=tm.name if tm else "Unknown Team",
        requested_by_email=usr.email if usr else None,
        status=r.status,
        message=r.message,
        review_note=r.review_note,
        created_at=r.created_at,
        reviewed_at=r.reviewed_at,
    )


def _create_intervention_internal(
    db: Session,
    *,
    incident: Incident,
    team: EmergencyTeam,
    actor: User,
    notes: str | None,
) -> Intervention:
    route = apply_road_route_to_team(team, incident)
    eta_min = route.duration_min
    team.assigned_incident_id = incident.id
    team.status = "ASSIGNED"
    team.updated_at = datetime.now(UTC)
    if (incident.lifecycle_state or "DETECTED") in {"DETECTED", "UNDER_VERIFICATION", "CONFIRMED"}:
        incident.lifecycle_state = "TEAM_ASSIGNED"

    iv = Intervention(
        incident_id=incident.id,
        team_id=team.id,
        assigned_by_user_id=actor.id,
        status="ASSIGNED",
        notes=notes,
    )
    db.add(iv)
    db.flush()
    db.add(
        InterventionHistory(
            intervention_id=iv.id,
            changed_by_user_id=actor.id,
            previous_status=None,
            new_status="ASSIGNED",
            comment=notes or f"Assigned to {team.team_code}",
        )
    )
    emit_operational_alert(
        db,
        incident=incident,
        alert_type="TEAM_DISPATCH",
        zone_key=team.team_code,
        severity=incident.severity,
        message=(
            f"Team {team.team_code} assigned to {incident.incident_code} (est. ETA {eta_min:.0f}m)."
        ),
        details={"intervention_id": iv.id, "team_code": team.team_code, "eta_min": eta_min},
    )
    db.add(
        Notification(
            target_role="EMERGENCY_TEAM",
            incident_id=incident.id,
            category="ASSIGNMENT",
            title=f"New Assignment: {incident.incident_code}",
            message=f"{team.team_code} assigned to {incident.name}. ETA {eta_min:.0f} min.",
            severity=incident.severity,
        )
    )
    return iv


def _check_team_leader_or_solo(db: Session, mem: TeamMember) -> bool:
    if mem.is_leader:
        return True
    has_leader = (
        db.execute(
            select(TeamMember).where(
                TeamMember.team_id == mem.team_id, TeamMember.is_leader.is_(True)
            )
        ).scalar_one_or_none()
        is not None
    )
    return not has_leader


def _infer_team_region(team: EmergencyTeam, user: User | None = None) -> str:
    if user and user.assigned_region:
        return user.assigned_region
    code = (team.team_code + " " + team.name).upper()
    if "TIZI" in code:
        return "Tizi Ouzou, Algeria"
    if "TARF" in code:
        return "El Tarf, Algeria"
    if "BEJAIA" in code:
        return "Bejaia, Algeria"
    return "Northern Algeria Operations Zone"


def _sanitize_team_status(team: EmergencyTeam) -> str:
    if team.status == "CONTAINED":
        return "ON_SCENE" if team.assigned_incident_id is not None else "AVAILABLE"
    return team.status


@router.get("/teams/me", response_model=TeamMembershipInfoOut | None)
def get_my_team(
    user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> TeamMembershipInfoOut | None:
    mem = get_user_membership(db, user.id)
    if mem is None:
        return None
    team = db.get(EmergencyTeam, mem.team_id)
    if team is None:
        return None
    return TeamMembershipInfoOut(
        team_id=team.id,
        team_code=team.team_code,
        team_name=team.name,
        status=_sanitize_team_status(team),
        is_leader=bool(mem.is_leader),
        assigned_incident_id=team.assigned_incident_id,
        eta_min=team.eta_min,
        region=_infer_team_region(team, user),
        station_lat=team.station_lat,
        station_lon=team.station_lon,
        updated_at=team.updated_at,
    )


@router.get("/interventions", response_model=list[InterventionOut])
def list_interventions(
    _admin: User = Depends(_require_admin), db: Session = Depends(get_db)
) -> list[InterventionOut]:
    rows = db.execute(select(Intervention).order_by(Intervention.id.desc())).scalars().all()
    return [_intervention_to_out(db, r) for r in rows]


@router.post("/interventions", response_model=InterventionOut, status_code=status.HTTP_201_CREATED)
def create_intervention(
    req: CreateInterventionRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> InterventionOut:
    inc = db.get(Incident, req.incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    tm = db.get(EmergencyTeam, req.team_id)
    if tm is None:
        raise HTTPException(status_code=404, detail="Emergency team not found")

    iv = _create_intervention_internal(db, incident=inc, team=tm, actor=admin, notes=req.notes)
    record_audit_log(
        db,
        user=admin,
        action="INTERVENTION_ASSIGN",
        resource_type="intervention",
        resource_id=str(iv.id),
        new_state={"incident_id": inc.id, "team_id": tm.id, "status": iv.status},
    )
    db.commit()
    db.refresh(iv)
    event_broker.publish(
        "INTERVENTION_ASSIGNED",
        {
            "intervention_id": iv.id,
            "incident_id": inc.id,
            "incident_code": inc.incident_code,
            "team_id": tm.id,
            "team_code": tm.team_code,
        },
        target_roles={"ADMIN", "EMERGENCY_TEAM"},
        target_team_id=tm.id,
    )
    return _intervention_to_out(db, iv)


@router.get("/interventions/mine", response_model=list[InterventionOut])
def list_my_interventions(
    user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> list[InterventionOut]:
    if user.role == "ADMIN":
        rows = db.execute(select(Intervention).order_by(Intervention.id.desc())).scalars().all()
        return [_intervention_to_out(db, r) for r in rows]
    mem = get_user_membership(db, user.id)
    if mem is None:
        return []
    rows = (
        db.execute(
            select(Intervention)
            .where(Intervention.team_id == mem.team_id)
            .order_by(Intervention.id.desc())
        )
        .scalars()
        .all()
    )
    return [_intervention_to_out(db, r) for r in rows]


@router.patch("/interventions/{intervention_id}/status", response_model=InterventionOut)
def update_intervention_status(
    intervention_id: int,
    req: UpdateInterventionStatusRequest,
    user: User = Depends(_require_ops),
    db: Session = Depends(get_db),
) -> InterventionOut:
    iv = db.get(Intervention, intervention_id)
    if iv is None:
        raise HTTPException(status_code=404, detail="Intervention not found")

    if user.role == "EMERGENCY_TEAM":
        mem = get_user_membership(db, user.id)
        if mem is None or mem.team_id != iv.team_id:
            raise HTTPException(status_code=403, detail="You can only update your own team")
        if not _check_team_leader_or_solo(db, mem):
            raise HTTPException(
                status_code=403,
                detail="Only the designated team leader can update overall intervention status",
            )

    prev = iv.status
    iv.status = req.status
    iv.updated_at = datetime.now(UTC)

    team = db.get(EmergencyTeam, iv.team_id)
    inc = db.get(Incident, iv.incident_id)
    if team is not None:
        if req.status in {"COMPLETED", "CANCELLED"}:
            team.status = "AVAILABLE"
            team.assigned_incident_id = None
            team.eta_min = None
            clear_team_route(team)
            team.current_lat = team.station_lat
            team.current_lon = team.station_lon
        elif req.status == "ACKNOWLEDGED":
            team.status = "ASSIGNED"
        elif req.status in {"ON_SITE", "IN_PROGRESS"}:
            team.status = "ON_SCENE"
            if inc is not None:
                team.current_lat = inc.centroid_lat
                team.current_lon = inc.centroid_lon
                team.eta_min = 0.0
                inc.lifecycle_state = "ON_SCENE"
        elif req.status == "EN_ROUTE":
            team.status = "EN_ROUTE"
            if inc is not None:
                inc.lifecycle_state = "EN_ROUTE"
                if not team.route_coords:
                    apply_road_route_to_team(team, inc)

    if inc is not None and req.status == "COMPLETED":
        inc.lifecycle_state = "CONTAINED"

    db.add(
        InterventionHistory(
            intervention_id=iv.id,
            changed_by_user_id=user.id,
            previous_status=prev,
            new_status=req.status,
            comment=req.comment,
        )
    )
    record_audit_log(
        db,
        user=user,
        action="INTERVENTION_STATUS",
        resource_type="intervention",
        resource_id=str(iv.id),
        previous_state={"status": prev},
        new_state={"status": req.status},
    )
    db.commit()
    db.refresh(iv)
    event_broker.publish(
        "INTERVENTION_STATUS",
        {"intervention_id": iv.id, "status": iv.status, "team_id": iv.team_id},
        target_roles={"ADMIN", "EMERGENCY_TEAM"},
        target_team_id=iv.team_id,
    )
    return _intervention_to_out(db, iv)


@router.get("/interventions/{intervention_id}/history", response_model=list[InterventionHistoryOut])
def get_intervention_history(
    intervention_id: int, user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> list[InterventionHistoryOut]:
    iv = db.get(Intervention, intervention_id)
    if iv is None:
        raise HTTPException(status_code=404, detail="Intervention not found")
    if user.role == "EMERGENCY_TEAM":
        mem = get_user_membership(db, user.id)
        if mem is None or mem.team_id != iv.team_id:
            raise HTTPException(status_code=403, detail="Unauthorized for this intervention")

    rows = (
        db.execute(
            select(InterventionHistory)
            .where(InterventionHistory.intervention_id == intervention_id)
            .order_by(InterventionHistory.id.asc())
        )
        .scalars()
        .all()
    )
    out: list[InterventionHistoryOut] = []
    for r in rows:
        usr = db.get(User, r.changed_by_user_id) if r.changed_by_user_id else None
        out.append(
            InterventionHistoryOut(
                id=r.id,
                intervention_id=r.intervention_id,
                changed_by_email=usr.email if usr else None,
                previous_status=r.previous_status,
                new_status=r.new_status,
                comment=r.comment,
                created_at=r.created_at,
            )
        )
    return out


@router.post(
    "/interventions/{intervention_id}/reports",
    response_model=FieldReportOut,
    status_code=status.HTTP_201_CREATED,
)
def submit_field_report(
    intervention_id: int,
    req: CreateFieldReportRequest,
    user: User = Depends(_require_ops),
    db: Session = Depends(get_db),
) -> FieldReportOut:
    iv = db.get(Intervention, intervention_id)
    if iv is None:
        raise HTTPException(status_code=404, detail="Intervention not found")
    if user.role == "EMERGENCY_TEAM":
        mem = get_user_membership(db, user.id)
        if mem is None or mem.team_id != iv.team_id:
            raise HTTPException(status_code=403, detail="Unauthorized for this intervention")

    if not req.save_as_draft:
        cutoff = datetime.now(UTC) - timedelta(seconds=120)
        dup = db.execute(
            select(FieldReport).where(
                FieldReport.author_user_id == user.id,
                FieldReport.intervention_id == iv.id,
                FieldReport.category == req.category.strip(),
                FieldReport.description == req.description.strip(),
                FieldReport.created_at >= cutoff,
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(
                status_code=409,
                detail="Duplicate report detected. Please modify or view your existing submission.",
            )

    rep = FieldReport(
        incident_id=iv.incident_id,
        intervention_id=iv.id,
        team_id=iv.team_id,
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
    inc = db.get(Incident, rep.incident_id)
    tm = db.get(EmergencyTeam, rep.team_id) if rep.team_id else None
    return FieldReportOut(
        id=rep.id,
        incident_id=rep.incident_id,
        incident_code=inc.incident_code if inc else None,
        intervention_id=rep.intervention_id,
        team_id=rep.team_id,
        team_code=tm.team_code if tm else None,
        author_email=user.email,
        title=rep.title,
        category=rep.category,
        description=rep.description,
        observed_at=rep.observed_at,
        notes=rep.notes,
        review_status=rep.review_status,
        admin_feedback=rep.admin_feedback,
        created_at=rep.created_at,
    )


@router.get("/field-reports/mine", response_model=list[FieldReportOut])
def list_my_field_reports(
    user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> list[FieldReportOut]:
    rows = (
        db.execute(
            select(FieldReport)
            .where(FieldReport.author_user_id == user.id)
            .order_by(FieldReport.id.desc())
        )
        .scalars()
        .all()
    )
    out: list[FieldReportOut] = []
    for r in rows:
        inc = db.get(Incident, r.incident_id)
        tm = db.get(EmergencyTeam, r.team_id) if r.team_id else None
        out.append(
            FieldReportOut(
                id=r.id,
                incident_id=r.incident_id,
                incident_code=inc.incident_code if inc else None,
                intervention_id=r.intervention_id,
                team_id=r.team_id,
                team_code=tm.team_code if tm else None,
                author_email=user.email,
                title=r.title,
                category=r.category,
                description=r.description,
                observed_at=r.observed_at,
                notes=r.notes,
                review_status=r.review_status,
                admin_feedback=r.admin_feedback,
                created_at=r.created_at,
            )
        )
    return out


@router.post(
    "/intervention-requests",
    response_model=InterventionRequestOut,
    status_code=status.HTTP_201_CREATED,
)
def request_voluntary_intervention(
    req: CreateVoluntaryRequest,
    user: User = Depends(_require_ops),
    db: Session = Depends(get_db),
) -> InterventionRequestOut:
    inc = db.get(Incident, req.incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    mem = get_user_membership(db, user.id)
    if mem is None:
        raise HTTPException(status_code=400, detail="User is not assigned to an emergency team")
    if user.role == "EMERGENCY_TEAM" and not _check_team_leader_or_solo(db, mem):
        raise HTTPException(
            status_code=403,
            detail="Only the designated team leader can submit voluntary intervention requests",
        )

    existing_pending = db.execute(
        select(InterventionRequest).where(
            InterventionRequest.team_id == mem.team_id,
            InterventionRequest.incident_id == inc.id,
            InterventionRequest.status == "PENDING",
        )
    ).scalar_one_or_none()
    if existing_pending is not None:
        raise HTTPException(
            status_code=409,
            detail=f"A pending coordination request already exists for {inc.incident_code}.",
        )

    ir = InterventionRequest(
        incident_id=inc.id,
        team_id=mem.team_id,
        requested_by_user_id=user.id,
        status="PENDING",
        message=req.message,
    )
    db.add(ir)
    db.flush()
    db.add(
        Notification(
            target_role="ADMIN",
            incident_id=inc.id,
            category="INTERVENTION_REQUEST",
            title=f"Voluntary Request: {inc.incident_code}",
            message=f"Team #{mem.team_id} requested to participate on {inc.incident_code}.",
            severity=inc.severity,
        )
    )
    record_audit_log(
        db,
        user=user,
        action="INTERVENTION_REQUEST_CREATE",
        resource_type="intervention_request",
        resource_id=str(ir.id),
    )
    db.commit()
    db.refresh(ir)
    return _request_to_out(db, ir)


@router.get("/intervention-requests", response_model=list[InterventionRequestOut])
def list_intervention_requests(
    user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> list[InterventionRequestOut]:
    stmt = select(InterventionRequest)
    if user.role == "EMERGENCY_TEAM":
        mem = get_user_membership(db, user.id)
        if mem is None:
            return []
        stmt = stmt.where(InterventionRequest.team_id == mem.team_id)
    rows = db.execute(stmt.order_by(InterventionRequest.id.desc())).scalars().all()
    return [_request_to_out(db, r) for r in rows]


@router.patch("/intervention-requests/{request_id}/approve", response_model=InterventionRequestOut)
def approve_intervention_request(
    request_id: int,
    req: ReviewVoluntaryRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> InterventionRequestOut:
    ir = db.get(InterventionRequest, request_id)
    if ir is None:
        raise HTTPException(status_code=404, detail="Intervention request not found")
    if ir.status != "PENDING":
        raise HTTPException(status_code=409, detail="Request already reviewed")

    inc = db.get(Incident, ir.incident_id)
    tm = db.get(EmergencyTeam, ir.team_id)
    if inc is None or tm is None:
        raise HTTPException(status_code=404, detail="Incident or team missing")

    ir.status = "APPROVED"
    ir.reviewed_by_user_id = admin.id
    ir.review_note = req.review_note
    ir.reviewed_at = datetime.now(UTC)

    _create_intervention_internal(
        db,
        incident=inc,
        team=tm,
        actor=admin,
        notes=req.review_note or "Approved voluntary request",
    )
    record_audit_log(
        db,
        user=admin,
        action="INTERVENTION_REQUEST_APPROVE",
        resource_type="intervention_request",
        resource_id=str(ir.id),
        new_state={"status": "APPROVED"},
    )
    db.commit()
    db.refresh(ir)
    return _request_to_out(db, ir)


@router.patch("/intervention-requests/{request_id}/cancel", response_model=InterventionRequestOut)
def cancel_intervention_request(
    request_id: int,
    user: User = Depends(_require_ops),
    db: Session = Depends(get_db),
) -> InterventionRequestOut:
    ir = db.get(InterventionRequest, request_id)
    if ir is None:
        raise HTTPException(status_code=404, detail="Intervention request not found")
    if user.role == "EMERGENCY_TEAM":
        mem = get_user_membership(db, user.id)
        if mem is None or mem.team_id != ir.team_id:
            raise HTTPException(status_code=403, detail="Unauthorized for this request")
        if not _check_team_leader_or_solo(db, mem) and ir.requested_by_user_id != user.id:
            raise HTTPException(status_code=403, detail="Only leader or requester can cancel")
    if ir.status != "PENDING":
        raise HTTPException(status_code=409, detail="Only pending requests can be cancelled")
    ir.status = "CANCELLED"
    ir.reviewed_at = datetime.now(UTC)
    record_audit_log(
        db,
        user=user,
        action="INTERVENTION_REQUEST_CANCEL",
        resource_type="intervention_request",
        resource_id=str(ir.id),
        new_state={"status": "CANCELLED"},
    )
    db.commit()
    db.refresh(ir)
    return _request_to_out(db, ir)


@router.patch("/intervention-requests/{request_id}/reject", response_model=InterventionRequestOut)
def reject_intervention_request(
    request_id: int,
    req: ReviewVoluntaryRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> InterventionRequestOut:
    ir = db.get(InterventionRequest, request_id)
    if ir is None:
        raise HTTPException(status_code=404, detail="Intervention request not found")
    if ir.status != "PENDING":
        raise HTTPException(status_code=409, detail="Request already reviewed")
    ir.status = "REJECTED"
    ir.reviewed_by_user_id = admin.id
    ir.review_note = req.review_note
    ir.reviewed_at = datetime.now(UTC)
    db.add(
        Notification(
            user_id=ir.requested_by_user_id,
            target_role="EMERGENCY_TEAM",
            incident_id=ir.incident_id,
            category="INTERVENTION_REQUEST",
            title="Participation Request Declined",
            message=req.review_note or "Administrator declined the voluntary intervention request.",
            severity="MEDIUM",
        )
    )
    record_audit_log(
        db,
        user=admin,
        action="INTERVENTION_REQUEST_REJECT",
        resource_type="intervention_request",
        resource_id=str(ir.id),
        new_state={"status": "REJECTED"},
    )
    db.commit()
    db.refresh(ir)
    return _request_to_out(db, ir)


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[NotificationOut]:
    rows = (
        db.execute(
            select(Notification)
            .where(
                (Notification.user_id == user.id)
                | (Notification.user_id.is_(None) & (Notification.target_role == user.role))
            )
            .order_by(Notification.id.desc())
            .limit(100)
        )
        .scalars()
        .all()
    )
    return [
        NotificationOut(
            id=n.id,
            target_role=n.target_role,
            incident_id=n.incident_id,
            category=n.category,
            title=n.title,
            message=n.message,
            severity=n.severity,
            is_read=bool(n.is_read),
            created_at=n.created_at,
        )
        for n in rows
    ]


@router.patch("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationOut:
    n = db.get(Notification, notification_id)
    if n is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if n.user_id is not None:
        if n.user_id != user.id:
            raise HTTPException(status_code=403, detail="Unauthorized for notification")
    elif n.target_role != user.role:
        raise HTTPException(status_code=403, detail="Unauthorized for notification")
    n.is_read = True
    db.commit()
    db.refresh(n)
    return NotificationOut(
        id=n.id,
        target_role=n.target_role,
        incident_id=n.incident_id,
        category=n.category,
        title=n.title,
        message=n.message,
        severity=n.severity,
        is_read=bool(n.is_read),
        created_at=n.created_at,
    )


@router.patch("/notifications/read-all")
def mark_all_notifications_read(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    rows = (
        db.execute(
            select(Notification).where(
                (
                    (Notification.user_id == user.id)
                    | (Notification.user_id.is_(None) & (Notification.target_role == user.role))
                ),
                Notification.is_read.is_(False),
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        row.is_read = True
    db.commit()
    return {"marked_read": len(rows)}


@router.get("/team/drone-alerts", response_model=list[TeamDroneAlertOut])
def list_sanitized_drone_alerts(
    _user: User = Depends(_require_ops), db: Session = Depends(get_db)
) -> list[TeamDroneAlertOut]:
    """Return reviewed simulated recon advisories WITHOUT depot codes, coordinates, battery, or routes."""
    rows = (
        db.execute(
            select(AlertLog)
            .where(AlertLog.alert_type == "UAV_DISPATCH", AlertLog.status == "SENT")
            .order_by(AlertLog.id.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    out: list[TeamDroneAlertOut] = []
    for r in rows:
        details = r.details if isinstance(r.details, dict) else {}
        mission_id = details.get("mission_id")
        mission = db.get(UavMission, int(mission_id)) if mission_id is not None else None
        if mission is not None:
            summary = (
                f"Sanitized reconnaissance advisory ({mission.status}): "
                f"coverage mode {mission.coverage_type}; perimeter check {mission.feasibility_status}."
            )
            if mission.achieved_coverage_pct and mission.status == "COMPLETED":
                summary += f" Achieved {mission.achieved_coverage_pct:.0f}% simulated coverage."
        else:
            summary = (
                f"Sanitized reconnaissance hazard alert for {r.incident_code} "
                f"(severity: {r.severity})."
            )
        grouped_note = (
            f" ({r.suppressed_count} grouped duplicates)" if (r.suppressed_count or 0) > 0 else ""
        )
        out.append(
            TeamDroneAlertOut(
                id=r.id,
                incident_id=r.incident_id,
                incident_code=r.incident_code,
                severity=r.severity,
                message=f"[SIMULATED RECON] {summary}{grouped_note}",
                advisory_summary=summary,
                review_status="REVIEWED",
                suppressed_count=int(getattr(r, "suppressed_count", 0) or 0),
                created_at=r.created_at,
                acknowledged=bool(r.acknowledged),
                acknowledged_at=r.acknowledged_at,
                simulated=True,
            )
        )
    return out
