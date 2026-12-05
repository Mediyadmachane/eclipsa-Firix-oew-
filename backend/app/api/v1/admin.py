from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from shapely.geometry import Point, mapping
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.auth import user_to_out
from app.core.realtime import event_broker
from app.core.security import hash_password, record_audit_log, require_roles
from app.db.session import get_db
from app.models import (
    AlertLog,
    AuditLog,
    CitizenReport,
    EmergencyTeam,
    FieldReport,
    Incident,
    Intervention,
    InterventionRequest,
    Notification,
    PublicWarning,
    TeamMember,
    ThermalDetection,
    ThreatAssessment,
    UavMission,
    User,
)
from app.schemas.phase9 import EmergencyTeamOut
from app.schemas.phase10 import (
    AdminCitizenReportOut,
    AdminCreateTeamRequest,
    AdminCreateUserRequest,
    AdminStatsOut,
    AdminUpdateUserRequest,
    AssignTeamMemberRequest,
    AuditLogOut,
    CreatePublicWarningRequest,
    DetectionDateBucketOut,
    FieldReportOut,
    PublicWarningOut,
    ReviewReportRequest,
    UpdatePublicWarningRequest,
    UserOut,
)

router = APIRouter(prefix="/admin", tags=["phase10-admin"])
_require_admin = require_roles("ADMIN")


def _warning_to_out(w: PublicWarning) -> PublicWarningOut:
    return PublicWarningOut(
        id=w.id,
        incident_id=w.incident_id,
        title=w.title,
        area_summary=w.area_summary,
        severity=w.severity,
        public_message=w.public_message,
        safety_instructions=w.safety_instructions,
        danger_geometry=w.danger_geometry,
        status=w.status,
        published_at=w.published_at,
        expires_at=w.expires_at,
        updated_at=w.updated_at,
    )


@router.get("/stats", response_model=AdminStatsOut)
def get_admin_stats(
    _admin: User = Depends(_require_admin), db: Session = Depends(get_db)
) -> AdminStatsOut:
    incidents = db.execute(select(Incident)).scalars().all()
    threats = db.execute(select(ThreatAssessment)).scalars().all()
    threat_zones = {
        t.zone_id for t in threats if t.intersects_now or t.intersects_6h or t.eti_hours is not None
    }
    alerts = db.execute(select(AlertLog)).scalars().all()
    unack = sum(
        1
        for a in alerts
        if a.status == "SENT" and not bool(a.acknowledged) and not bool(a.resolved)
    )
    latest_det = db.execute(select(func.max(ThermalDetection.acq_time))).scalar()

    det_rows = db.execute(
        select(ThermalDetection.acq_time, ThermalDetection.classification)
    ).all()
    date_buckets: dict[str, dict[str, int]] = {}
    for acq_time, classification in det_rows:
        day_key = acq_time.strftime("%Y-%m-%d") if acq_time is not None else "Unknown"
        bucket = date_buckets.setdefault(day_key, {"total": 0, "wildfire": 0})
        bucket["total"] += 1
        if classification == "WILDFIRE_CANDIDATE":
            bucket["wildfire"] += 1
    detections_by_date = [
        DetectionDateBucketOut(
            date=day_key,
            total=vals["total"],
            wildfire=vals["wildfire"],
        )
        for day_key, vals in sorted(date_buckets.items())[-14:]
    ]

    return AdminStatsOut(
        total_detections=len(det_rows),
        active_incidents=sum(1 for i in incidents if i.status == "ACTIVE"),
        confirmed_incidents=sum(
            1
            for i in incidents
            if (i.lifecycle_state or "")
            in {"CONFIRMED", "TEAM_ASSIGNED", "EN_ROUTE", "ON_SCENE", "CONTAINED"}
        ),
        critical_incidents=sum(
            1 for i in incidents if i.status == "ACTIVE" and i.severity == "CRITICAL"
        ),
        threatened_zones=len(threat_zones),
        total_alerts=sum(1 for a in alerts if a.status == "SENT"),
        unacknowledged_alerts=unack,
        available_teams=db.execute(
            select(func.count(EmergencyTeam.id)).where(EmergencyTeam.status == "AVAILABLE")
        ).scalar()
        or 0,
        active_interventions=db.execute(
            select(func.count(Intervention.id)).where(
                Intervention.status.in_(
                    ["ASSIGNED", "ACKNOWLEDGED", "EN_ROUTE", "ON_SITE", "IN_PROGRESS"]
                )
            )
        ).scalar()
        or 0,
        pending_requests=db.execute(
            select(func.count(InterventionRequest.id)).where(
                InterventionRequest.status == "PENDING"
            )
        ).scalar()
        or 0,
        active_uav_missions=db.execute(
            select(func.count(UavMission.id)).where(
                UavMission.status.in_(["ACTIVE", "RETURNING"])
            )
        ).scalar()
        or 0,
        published_warnings=db.execute(
            select(func.count(PublicWarning.id)).where(PublicWarning.status == "PUBLISHED")
        ).scalar()
        or 0,
        pending_field_reports=db.execute(
            select(func.count(FieldReport.id)).where(FieldReport.review_status == "PENDING")
        ).scalar()
        or 0,
        pending_citizen_reports=db.execute(
            select(func.count(CitizenReport.id)).where(CitizenReport.review_status == "PENDING")
        ).scalar()
        or 0,
        total_users=db.execute(select(func.count(User.id))).scalar() or 0,
        latest_detection_at=latest_det,
        detections_by_date=detections_by_date,
    )


@router.get("/users", response_model=list[UserOut])
def list_users(
    role: str | None = Query(default=None),
    _admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    stmt = select(User)
    if role:
        stmt = stmt.where(User.role == role.upper())
    rows = db.execute(stmt.order_by(User.id.asc())).scalars().all()
    return [user_to_out(db, u) for u in rows]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    req: AdminCreateUserRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> UserOut:
    email_norm = req.email.strip().lower()
    if db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Email already registered")

    if req.team_id is not None and db.get(EmergencyTeam, req.team_id) is None:
        raise HTTPException(status_code=404, detail="Emergency team not found")

    u = User(
        email=email_norm,
        full_name=req.full_name.strip(),
        password_hash=hash_password(req.password),
        role=req.role,
        is_active=True,
        assigned_region=req.assigned_region,
        preferred_region=req.preferred_region,
        phone=req.phone,
    )
    db.add(u)
    db.flush()

    if req.team_id is not None:
        db.add(TeamMember(user_id=u.id, team_id=req.team_id, is_leader=req.is_leader))

    record_audit_log(
        db,
        user=admin,
        action="USER_CREATE",
        resource_type="user",
        resource_id=str(u.id),
        new_state={"email": u.email, "role": u.role, "team_id": req.team_id},
    )
    db.commit()
    db.refresh(u)
    return user_to_out(db, u)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    req: AdminUpdateUserRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> UserOut:
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status_code=404, detail="User not found")
    prev = {"role": u.role, "is_active": u.is_active}

    if req.full_name is not None:
        u.full_name = req.full_name.strip()
    if req.role is not None:
        u.role = req.role
    if req.is_active is not None:
        u.is_active = req.is_active
    if req.assigned_region is not None:
        u.assigned_region = req.assigned_region

    if req.team_id is not None:
        if db.get(EmergencyTeam, req.team_id) is None:
            raise HTTPException(status_code=404, detail="Emergency team not found")
        mem = db.execute(select(TeamMember).where(TeamMember.user_id == u.id)).scalar_one_or_none()
        if mem is None:
            db.add(
                TeamMember(
                    user_id=u.id,
                    team_id=req.team_id,
                    is_leader=bool(req.is_leader),
                )
            )
        else:
            mem.team_id = req.team_id
            if req.is_leader is not None:
                mem.is_leader = req.is_leader
    elif req.is_leader is not None:
        mem = db.execute(select(TeamMember).where(TeamMember.user_id == u.id)).scalar_one_or_none()
        if mem is not None:
            mem.is_leader = req.is_leader

    record_audit_log(
        db,
        user=admin,
        action="USER_UPDATE",
        resource_type="user",
        resource_id=str(u.id),
        previous_state=prev,
        new_state={"role": u.role, "is_active": u.is_active, "team_id": req.team_id},
    )
    db.commit()
    db.refresh(u)
    return user_to_out(db, u)


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    action: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    _admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action.upper())
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type.lower())
    rows = db.execute(stmt.order_by(AuditLog.id.desc()).limit(limit)).scalars().all()
    return [
        AuditLogOut(
            id=r.id,
            user_email=r.user_email,
            action=r.action,
            resource_type=r.resource_type,
            resource_id=r.resource_id,
            previous_state=r.previous_state,
            new_state=r.new_state,
            result=r.result,
            details=r.details or {},
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/teams", response_model=EmergencyTeamOut, status_code=status.HTTP_201_CREATED)
def create_team(
    req: AdminCreateTeamRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> EmergencyTeamOut:
    code = req.team_code.strip().upper()
    existing_team = db.execute(
        select(EmergencyTeam).where(EmergencyTeam.team_code == code)
    ).scalar_one_or_none()
    if existing_team is not None:
        raise HTTPException(status_code=409, detail="Team code already exists")
    team = EmergencyTeam(
        team_code=code,
        name=req.name.strip(),
        station_lat=req.station_lat,
        station_lon=req.station_lon,
        current_lat=req.station_lat,
        current_lon=req.station_lon,
        status="AVAILABLE",
        needs_support=False,
    )
    db.add(team)
    db.flush()
    record_audit_log(
        db,
        user=admin,
        action="TEAM_CREATE",
        resource_type="emergency_team",
        resource_id=str(team.id),
        new_state={"team_code": code, "name": team.name},
    )
    db.commit()
    db.refresh(team)
    return EmergencyTeamOut(
        id=team.id,
        team_code=team.team_code,
        name=team.name,
        station_lat=team.station_lat,
        station_lon=team.station_lon,
        current_lat=team.current_lat,
        current_lon=team.current_lon,
        status=team.status,
        needs_support=bool(team.needs_support),
        assigned_incident_id=team.assigned_incident_id,
        assigned_incident_code=None,
        eta_min=team.eta_min,
        updated_at=team.updated_at,
    )


@router.post("/teams/{team_id}/members", response_model=UserOut)
def assign_team_member(
    team_id: int,
    req: AssignTeamMemberRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> UserOut:
    if db.get(EmergencyTeam, team_id) is None:
        raise HTTPException(status_code=404, detail="Team not found")
    u = db.get(User, req.user_id)
    if u is None:
        raise HTTPException(status_code=404, detail="User not found")
    mem = db.execute(select(TeamMember).where(TeamMember.user_id == u.id)).scalar_one_or_none()
    if mem is None:
        db.add(TeamMember(user_id=u.id, team_id=team_id, is_leader=req.is_leader))
    else:
        mem.team_id = team_id
        mem.is_leader = req.is_leader
    record_audit_log(
        db,
        user=admin,
        action="TEAM_MEMBER_ASSIGN",
        resource_type="team_member",
        resource_id=f"{team_id}:{u.id}",
        new_state={"team_id": team_id, "user_id": u.id, "is_leader": req.is_leader},
    )
    db.commit()
    return user_to_out(db, u)


@router.get("/public-warnings", response_model=list[PublicWarningOut])
def list_all_public_warnings(
    _admin: User = Depends(_require_admin), db: Session = Depends(get_db)
) -> list[PublicWarningOut]:
    rows = db.execute(select(PublicWarning).order_by(PublicWarning.id.desc())).scalars().all()
    return [_warning_to_out(w) for w in rows]


@router.post(
    "/public-warnings", response_model=PublicWarningOut, status_code=status.HTTP_201_CREATED
)
def create_public_warning(
    req: CreatePublicWarningRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> PublicWarningOut:
    geom = req.danger_geometry
    if geom is None and req.incident_id is not None:
        inc = db.get(Incident, req.incident_id)
        if inc is None:
            raise HTTPException(status_code=404, detail="Referenced incident not found")
        # Derive general approved area (buffered footprint polygon or centroid circle)
        if inc.footprint_geom is not None:
            geom = mapping(inc.footprint_geom.buffer(0.015))
        else:
            geom = mapping(Point(inc.centroid_lon, inc.centroid_lat).buffer(0.02))

    w = PublicWarning(
        incident_id=req.incident_id,
        title=req.title.strip(),
        area_summary=req.area_summary.strip(),
        severity=req.severity,
        public_message=req.public_message.strip(),
        safety_instructions=req.safety_instructions.strip(),
        danger_geometry=geom,
        status="DRAFT",
        created_by_user_id=admin.id,
        expires_at=req.expires_at,
    )
    db.add(w)
    db.flush()
    record_audit_log(
        db,
        user=admin,
        action="WARNING_CREATE",
        resource_type="public_warning",
        resource_id=str(w.id),
        new_state={"status": "DRAFT", "severity": w.severity},
    )
    db.commit()
    db.refresh(w)
    return _warning_to_out(w)


@router.patch("/public-warnings/{warning_id}", response_model=PublicWarningOut)
def update_public_warning(
    warning_id: int,
    req: UpdatePublicWarningRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> PublicWarningOut:
    w = db.get(PublicWarning, warning_id)
    if w is None:
        raise HTTPException(status_code=404, detail="Public warning not found")
    if req.title is not None:
        w.title = req.title.strip()
    if req.area_summary is not None:
        w.area_summary = req.area_summary.strip()
    if req.severity is not None:
        w.severity = req.severity
    if req.public_message is not None:
        w.public_message = req.public_message.strip()
    if req.safety_instructions is not None:
        w.safety_instructions = req.safety_instructions.strip()
    if req.expires_at is not None:
        w.expires_at = req.expires_at
    w.updated_at = datetime.now(UTC)
    if w.status == "PUBLISHED":
        db.add(
            Notification(
                user_id=None,
                target_role="CITIZEN",
                incident_id=w.incident_id,
                category="PUBLIC_WARNING",
                title=f"Updated Warning: {w.title}",
                message=f"{w.area_summary}: {w.public_message}",
                severity=w.severity,
            )
        )
    record_audit_log(
        db,
        user=admin,
        action="WARNING_UPDATE",
        resource_type="public_warning",
        resource_id=str(w.id),
    )
    db.commit()
    db.refresh(w)
    if w.status == "PUBLISHED":
        event_broker.publish(
            "PUBLIC_WARNING_PUBLISHED",
            {
                "warning_id": w.id,
                "title": w.title,
                "area_summary": w.area_summary,
                "severity": w.severity,
                "danger_geometry": w.danger_geometry,
            },
            target_roles={"ADMIN", "EMERGENCY_TEAM", "CITIZEN"},
        )
    return _warning_to_out(w)


@router.post("/public-warnings/{warning_id}/publish", response_model=PublicWarningOut)
def publish_public_warning(
    warning_id: int,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> PublicWarningOut:
    w = db.get(PublicWarning, warning_id)
    if w is None:
        raise HTTPException(status_code=404, detail="Public warning not found")
    prev = w.status
    w.status = "PUBLISHED"
    w.published_by_user_id = admin.id
    w.published_at = datetime.now(UTC)
    w.updated_at = datetime.now(UTC)
    db.add(
        Notification(
            target_role="CITIZEN",
            incident_id=w.incident_id,
            category="PUBLIC_WARNING",
            title=w.title,
            message=f"{w.area_summary}: {w.public_message}",
            severity=w.severity,
        )
    )
    record_audit_log(
        db,
        user=admin,
        action="WARNING_PUBLISH",
        resource_type="public_warning",
        resource_id=str(w.id),
        previous_state={"status": prev},
        new_state={"status": "PUBLISHED"},
    )
    db.commit()
    db.refresh(w)
    event_broker.publish(
        "PUBLIC_WARNING_PUBLISHED",
        {
            "warning_id": w.id,
            "title": w.title,
            "area_summary": w.area_summary,
            "severity": w.severity,
            "danger_geometry": w.danger_geometry,
        },
        target_roles={"ADMIN", "EMERGENCY_TEAM", "CITIZEN"},
    )
    return _warning_to_out(w)


@router.post("/public-warnings/{warning_id}/withdraw", response_model=PublicWarningOut)
def withdraw_public_warning(
    warning_id: int,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> PublicWarningOut:
    w = db.get(PublicWarning, warning_id)
    if w is None:
        raise HTTPException(status_code=404, detail="Public warning not found")
    prev = w.status
    w.status = "WITHDRAWN"
    w.updated_at = datetime.now(UTC)
    record_audit_log(
        db,
        user=admin,
        action="WARNING_WITHDRAW",
        resource_type="public_warning",
        resource_id=str(w.id),
        previous_state={"status": prev},
        new_state={"status": "WITHDRAWN"},
    )
    db.commit()
    db.refresh(w)
    event_broker.publish(
        "PUBLIC_WARNING_WITHDRAWN",
        {"warning_id": w.id},
        target_roles={"ADMIN", "EMERGENCY_TEAM", "CITIZEN"},
    )
    return _warning_to_out(w)


@router.get("/citizen-reports", response_model=list[AdminCitizenReportOut])
def list_citizen_reports_admin(
    _admin: User = Depends(_require_admin), db: Session = Depends(get_db)
) -> list[AdminCitizenReportOut]:
    rows = db.execute(select(CitizenReport).order_by(CitizenReport.id.desc())).scalars().all()
    out: list[AdminCitizenReportOut] = []
    for r in rows:
        inc = db.get(Incident, r.incident_id) if r.incident_id else None
        usr = db.get(User, r.user_id) if r.user_id else None
        out.append(
            AdminCitizenReportOut(
                id=r.id,
                incident_id=r.incident_id,
                incident_code=inc.incident_code if inc else None,
                user_email=usr.email if usr else None,
                category=r.category,
                confirms_fire=bool(r.confirms_fire),
                note=r.note,
                reporter_lat=r.reporter_lat,
                reporter_lon=r.reporter_lon,
                review_status=r.review_status,
                admin_feedback=r.admin_feedback,
                created_at=r.created_at,
            )
        )
    return out


@router.patch("/citizen-reports/{report_id}/review", response_model=AdminCitizenReportOut)
def review_citizen_report(
    report_id: int,
    req: ReviewReportRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> AdminCitizenReportOut:
    r = db.get(CitizenReport, report_id)
    if r is None:
        raise HTTPException(status_code=404, detail="Citizen report not found")
    if req.incident_id is not None:
        if db.get(Incident, req.incident_id) is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        r.incident_id = req.incident_id
    r.review_status = req.review_status
    r.admin_feedback = req.admin_feedback
    now_ts = datetime.now(UTC)
    r.reviewed_at = now_ts
    r.updated_at = now_ts
    hist = list(r.review_history) if isinstance(r.review_history, list) else []
    hist.append(
        {
            "status": r.review_status,
            "timestamp": now_ts.isoformat(),
            "note": req.admin_feedback,
        }
    )
    r.review_history = hist

    if r.user_id is not None:
        db.add(
            Notification(
                user_id=r.user_id,
                target_role="CITIZEN",
                incident_id=r.incident_id,
                category="REPORT_REVIEW",
                title=f"Report REP-{r.id} updated: {r.review_status.replace('_', ' ').title()}",
                message=req.admin_feedback or f"Your report status is now {r.review_status}.",
                severity="MEDIUM",
            )
        )

    record_audit_log(
        db,
        user=admin,
        action="CITIZEN_REPORT_REVIEW",
        resource_type="citizen_report",
        resource_id=str(r.id),
        new_state={"review_status": r.review_status, "incident_id": r.incident_id},
    )
    db.commit()
    db.refresh(r)
    if r.user_id is not None:
        event_broker.publish(
            "CITIZEN_REPORT_REVIEWED",
            {"report_id": r.id, "review_status": r.review_status},
            target_user_id=r.user_id,
        )
    inc = db.get(Incident, r.incident_id) if r.incident_id else None
    usr = db.get(User, r.user_id) if r.user_id else None
    return AdminCitizenReportOut(
        id=r.id,
        incident_id=r.incident_id,
        incident_code=inc.incident_code if inc else None,
        user_email=usr.email if usr else None,
        category=r.category,
        confirms_fire=bool(r.confirms_fire),
        note=r.note,
        reporter_lat=r.reporter_lat,
        reporter_lon=r.reporter_lon,
        review_status=r.review_status,
        admin_feedback=r.admin_feedback,
        created_at=r.created_at,
    )


@router.get("/field-reports", response_model=list[FieldReportOut])
def list_field_reports_admin(
    _admin: User = Depends(_require_admin), db: Session = Depends(get_db)
) -> list[FieldReportOut]:
    rows = db.execute(select(FieldReport).order_by(FieldReport.id.desc())).scalars().all()
    out: list[FieldReportOut] = []
    for r in rows:
        inc = db.get(Incident, r.incident_id)
        tm = db.get(EmergencyTeam, r.team_id) if r.team_id else None
        usr = db.get(User, r.author_user_id)
        out.append(
            FieldReportOut(
                id=r.id,
                incident_id=r.incident_id,
                incident_code=inc.incident_code if inc else None,
                intervention_id=r.intervention_id,
                team_id=r.team_id,
                team_code=tm.team_code if tm else None,
                author_email=usr.email if usr else None,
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


@router.patch("/field-reports/{report_id}/review", response_model=FieldReportOut)
def review_field_report(
    report_id: int,
    req: ReviewReportRequest,
    admin: User = Depends(_require_admin),
    db: Session = Depends(get_db),
) -> FieldReportOut:
    r = db.get(FieldReport, report_id)
    if r is None:
        raise HTTPException(status_code=404, detail="Field report not found")
    r.review_status = req.review_status
    r.admin_feedback = req.admin_feedback
    record_audit_log(
        db,
        user=admin,
        action="FIELD_REPORT_REVIEW",
        resource_type="field_report",
        resource_id=str(r.id),
        new_state={"review_status": r.review_status},
    )
    db.commit()
    db.refresh(r)
    inc = db.get(Incident, r.incident_id)
    tm = db.get(EmergencyTeam, r.team_id) if r.team_id else None
    usr = db.get(User, r.author_user_id)
    return FieldReportOut(
        id=r.id,
        incident_id=r.incident_id,
        incident_code=inc.incident_code if inc else None,
        intervention_id=r.intervention_id,
        team_id=r.team_id,
        team_code=tm.team_code if tm else None,
        author_email=usr.email if usr else None,
        category=r.category,
        description=r.description,
        observed_at=r.observed_at,
        notes=r.notes,
        review_status=r.review_status,
        admin_feedback=r.admin_feedback,
        created_at=r.created_at,
    )
