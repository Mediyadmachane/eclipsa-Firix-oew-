from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from shapely.geometry import mapping, shape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.realtime import event_broker
from app.core.security import get_current_user, record_audit_log
from app.db.session import get_db
from app.models import CitizenReport, Incident, Intervention, Notification, PublicWarning, User
from app.schemas.phase10 import (
    AlertCookiesRequest,
    CitizenReportHistoryEntry,
    DeviceLocationCookie,
    MatchedPublicWarningOut,
    PublicAssociatedWarningOut,
    PublicCitizenReportOut,
    PublicCitizenReportRequest,
    PublicCitizenReportUpdateRequest,
    PublicDashboardSummaryOut,
    PublicIncidentOut,
    PublicMatchedAlertsOut,
    PublicWarningOut,
    RegionalActivityPointOut,
    SearchAreaCookie,
)

DEVICE_COOKIE_NAME = "oew_device_location"
SEARCH_COOKIE_NAME = "oew_search_area"
COOKIE_MAX_AGE_SECONDS = 30 * 24 * 3600

WILAYA_CENTERS: list[tuple[str, float, float]] = [
    ("Tizi Ouzou", 36.7118, 4.0459),
    ("Bejaia", 36.7509, 5.0567),
    ("El Tarf", 36.7672, 8.3138),
    ("Algiers", 36.7538, 3.0588),
    ("Chlef", 36.1653, 1.3345),
    ("Bouira", 36.3749, 3.9020),
    ("Boumerdes", 36.7664, 3.4772),
    ("Blida", 36.4700, 2.8277),
    ("Jijel", 36.8206, 5.7667),
    ("Skikda", 36.8762, 6.9092),
    ("Annaba", 36.9000, 7.7667),
    ("Setif", 36.1911, 5.4137),
    ("Medea", 36.2642, 2.7539),
    ("Tipaza", 36.5897, 2.4475),
    ("Guelma", 36.4621, 7.4261),
    ("Souk Ahras", 36.2864, 7.9511),
    ("Ain Defla", 36.2640, 1.9679),
]

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MODERATE": 2, "MEDIUM": 2, "LOW": 3}
ALLOWED_ATTACHMENT_PREFIXES = (
    "data:image/png;base64,",
    "data:image/jpeg;base64,",
    "data:image/jpg;base64,",
    "data:image/webp;base64,",
)
MAX_ATTACHMENT_CHARS = 2_000_000

router = APIRouter(prefix="/public", tags=["phase10-public"])


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _is_active_published(w: PublicWarning, now: datetime) -> bool:
    if w.status != "PUBLISHED":
        return False
    exp = _as_utc(w.expires_at)
    if exp is None:
        return True
    return exp > now


def _effective_warning_status(w: PublicWarning, now: datetime) -> str:
    if w.status == "WITHDRAWN":
        return "WITHDRAWN"
    if w.status == "PUBLISHED":
        exp = _as_utc(w.expires_at)
        if exp is not None and exp <= now:
            return "EXPIRED"
        return "ACTIVE"
    return w.status


def _to_public_out(w: PublicWarning, now: datetime | None = None) -> PublicWarningOut:
    ref_now = now or datetime.now(UTC)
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
        effective_status=_effective_warning_status(w, ref_now),
        publishing_authority="Civil Protection Command",
        published_at=w.published_at,
        expires_at=w.expires_at,
        updated_at=w.updated_at,
    )


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _infer_public_region(inc: Incident, linked_warnings: list[PublicWarning]) -> str:
    if linked_warnings and linked_warnings[0].area_summary:
        return linked_warnings[0].area_summary.strip()
    best_name = "Northern Algeria"
    best_dist = 9999.0
    for name, wlat, wlon in WILAYA_CENTERS:
        d = _haversine_km(inc.centroid_lat, inc.centroid_lon, wlat, wlon)
        if d < best_dist:
            best_dist = d
            best_name = name
    return best_name if best_dist <= 95.0 else "Regional Sector"


def _is_publicly_released_incident(inc: Incident, warning_incident_ids: set[int]) -> bool:
    if inc.status == "FALSE_ALARM" or (inc.lifecycle_state or "").upper() == "FALSE_ALARM":
        return False
    if inc.id in warning_incident_ids:
        return True
    return (inc.lifecycle_state or "").upper() in {
        "CONFIRMED",
        "TEAM_ASSIGNED",
        "EN_ROUTE",
        "ON_SCENE",
        "CONTAINED",
    }


def _public_response_summary(
    db: Session, incident_id: int, has_warnings: bool
) -> str | None:
    ivs = (
        db.execute(
            select(Intervention)
            .where(Intervention.incident_id == incident_id)
            .order_by(Intervention.updated_at.desc(), Intervention.id.desc())
        )
        .scalars()
        .all()
    )
    active_ivs = [i for i in ivs if i.status != "CANCELLED"]
    if active_ivs:
        statuses = {i.status for i in active_ivs}
        if statuses & {"ON_SITE", "IN_PROGRESS", "EN_ROUTE"}:
            return "Response underway"
        if statuses & {"ASSIGNED", "ACKNOWLEDGED"}:
            return "Response team assigned"
        if "COMPLETED" in statuses:
            return "Response completed"
    if has_warnings:
        return "Emergency services notified"
    return None


def _incident_to_public_out(
    db: Session,
    inc: Incident,
    linked_warnings: list[PublicWarning],
) -> PublicIncidentOut:
    lifecycle = (inc.lifecycle_state or "DETECTED").upper()
    classification = (
        "Confirmed Wildfire"
        if lifecycle in {"CONFIRMED", "TEAM_ASSIGNED", "EN_ROUTE", "ON_SCENE", "CONTAINED"}
        else "Official Wildfire Advisory"
    )
    pub_status = "Contained" if lifecycle == "CONTAINED" else "Active"
    geom_dict = None
    if inc.footprint_geom is not None:
        try:
            geom_dict = mapping(inc.footprint_geom)
        except Exception:
            geom_dict = None

    first_pub = inc.first_seen
    if linked_warnings:
        pub_dates = [w.published_at for w in linked_warnings if w.published_at is not None]
        if pub_dates:
            first_pub = min(pub_dates, key=lambda d: _as_utc(d) or datetime.now(UTC))

    latest_upd = inc.updated_at
    if linked_warnings:
        upd_dates = [w.updated_at for w in linked_warnings if w.updated_at is not None]
        if upd_dates:
            cand = max(upd_dates, key=lambda d: _as_utc(d) or datetime.now(UTC))
            if (_as_utc(cand) or datetime.min.replace(tzinfo=UTC)) > (
                _as_utc(latest_upd) or datetime.min.replace(tzinfo=UTC)
            ):
                latest_upd = cand

    instructions = []
    seen_inst: set[str] = set()
    for w in linked_warnings:
        txt = (w.safety_instructions or "").strip()
        if txt and txt not in seen_inst:
            seen_inst.add(txt)
            instructions.append(txt)

    return PublicIncidentOut(
        id=inc.id,
        reference=inc.incident_code,
        name=inc.name,
        region=_infer_public_region(inc, linked_warnings),
        classification=classification,
        severity=inc.severity,
        status=pub_status,
        estimated_area_km2=round(float(inc.area_km2), 2) if inc.area_km2 is not None else None,
        boundary_status="verified" if inc.boundary_status == "verified" else "estimated",
        geometry=geom_dict,
        centroid_lat=round(float(inc.centroid_lat), 4),
        centroid_lon=round(float(inc.centroid_lon), 4),
        first_published_at=first_pub,
        latest_updated_at=latest_upd,
        public_response_summary=_public_response_summary(db, inc.id, bool(linked_warnings)),
        associated_warnings=[
            PublicAssociatedWarningOut(
                id=w.id,
                title=w.title,
                severity=w.severity,
                safety_instructions=w.safety_instructions,
                published_at=w.published_at,
            )
            for w in linked_warnings
        ],
        safety_instructions=instructions,
    )


def _sort_warnings(items: list[PublicWarning]) -> list[PublicWarning]:
    return sorted(
        items,
        key=lambda w: (
            SEVERITY_ORDER.get((w.severity or "").upper(), 99),
            -(_as_utc(w.published_at or w.updated_at) or datetime.min.replace(tzinfo=UTC)).timestamp(),
            -w.id,
        ),
    )


@router.get("/warnings", response_model=list[PublicWarningOut])
def list_published_warnings(
    _user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[PublicWarningOut]:
    """Return ONLY admin-approved active warnings sorted by severity and publication date."""
    now = datetime.now(UTC)
    rows = (
        db.execute(select(PublicWarning).where(PublicWarning.status == "PUBLISHED"))
        .scalars()
        .all()
    )
    active = _sort_warnings([w for w in rows if _is_active_published(w, now)])
    return [_to_public_out(w, now) for w in active]


@router.get("/warnings/history", response_model=list[PublicWarningOut])
def list_warning_history(
    _user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[PublicWarningOut]:
    """Return active, expired, and withdrawn public warnings (never unpublished drafts)."""
    now = datetime.now(UTC)
    rows = (
        db.execute(
            select(PublicWarning).where(PublicWarning.status.in_(["PUBLISHED", "WITHDRAWN"]))
        )
        .scalars()
        .all()
    )
    ordered = sorted(
        rows,
        key=lambda w: (
            -(_as_utc(w.updated_at or w.published_at) or datetime.min.replace(tzinfo=UTC)).timestamp(),
            -w.id,
        ),
    )
    return [_to_public_out(w, now) for w in ordered]


@router.get("/warnings/{warning_id}", response_model=PublicWarningOut)
def get_published_warning(
    warning_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicWarningOut:
    now = datetime.now(UTC)
    w = db.get(PublicWarning, warning_id)
    if w is None or w.status not in {"PUBLISHED", "WITHDRAWN"}:
        raise HTTPException(status_code=404, detail="Published public warning not found")
    return _to_public_out(w, now)


@router.get("/danger-zones")
def list_published_danger_zones(
    _user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[dict]:
    """Return approved general geographic warning zones derived from published warnings only."""
    now = datetime.now(UTC)
    rows = (
        db.execute(select(PublicWarning).where(PublicWarning.status == "PUBLISHED")).scalars().all()
    )
    zones = []
    for w in _sort_warnings(rows):
        if _is_active_published(w, now) and w.danger_geometry:
            zones.append(
                {
                    "warning_id": w.id,
                    "title": w.title,
                    "area_summary": w.area_summary,
                    "severity": w.severity,
                    "geometry": w.danger_geometry,
                }
            )
    return zones


@router.get("/incidents", response_model=list[PublicIncidentOut])
def list_public_incidents(
    region: str | None = Query(default=None, max_length=120),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PublicIncidentOut]:
    """Return ONLY publicly approved/confirmed wildfire incidents without sensitive ops data."""
    now = datetime.now(UTC)
    active_warnings = [
        w
        for w in db.execute(select(PublicWarning).where(PublicWarning.status == "PUBLISHED"))
        .scalars()
        .all()
        if _is_active_published(w, now)
    ]
    warnings_by_inc: dict[int, list[PublicWarning]] = {}
    for w in _sort_warnings(active_warnings):
        if w.incident_id is not None:
            warnings_by_inc.setdefault(w.incident_id, []).append(w)

    all_incidents = (
        db.execute(select(Incident).order_by(Incident.updated_at.desc(), Incident.id.desc()))
        .scalars()
        .all()
    )
    out: list[PublicIncidentOut] = []
    reg_q = (region or "").strip().lower()
    for inc in all_incidents:
        if not _is_publicly_released_incident(inc, set(warnings_by_inc.keys())):
            continue
        item = _incident_to_public_out(db, inc, warnings_by_inc.get(inc.id, []))
        if reg_q and reg_q != "all" and reg_q not in item.region.lower():
            continue
        out.append(item)
    return out


@router.get("/incidents/{incident_id}", response_model=PublicIncidentOut)
def get_public_incident(
    incident_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicIncidentOut:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Published incident not found")
    now = datetime.now(UTC)
    linked_warnings = [
        w
        for w in db.execute(
            select(PublicWarning).where(
                PublicWarning.incident_id == inc.id, PublicWarning.status == "PUBLISHED"
            )
        )
        .scalars()
        .all()
        if _is_active_published(w, now)
    ]
    if not _is_publicly_released_incident(inc, {inc.id} if linked_warnings else set()):
        raise HTTPException(status_code=404, detail="Published incident not found")
    return _incident_to_public_out(db, inc, _sort_warnings(linked_warnings))


@router.get("/dashboard-summary", response_model=PublicDashboardSummaryOut)
def get_public_dashboard_summary(
    region: str | None = Query(default=None, max_length=120),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicDashboardSummaryOut:
    """Real backend summary counts & regional confirmed-incident history for Citizen portal."""
    now = datetime.now(UTC)
    warnings = [
        w
        for w in db.execute(select(PublicWarning).where(PublicWarning.status == "PUBLISHED"))
        .scalars()
        .all()
        if _is_active_published(w, now)
    ]
    warnings_by_inc: dict[int, list[PublicWarning]] = {}
    for w in warnings:
        if w.incident_id is not None:
            warnings_by_inc.setdefault(w.incident_id, []).append(w)

    all_incidents = db.execute(select(Incident)).scalars().all()
    pub_incidents = [
        _incident_to_public_out(db, inc, warnings_by_inc.get(inc.id, []))
        for inc in all_incidents
        if _is_publicly_released_incident(inc, set(warnings_by_inc.keys()))
    ]

    region_set: set[str] = {name for name, _, _ in WILAYA_CENTERS[:10]}
    for w in warnings:
        if w.area_summary:
            region_set.add(w.area_summary.strip())
    for inc in pub_incidents:
        region_set.add(inc.region)
    if user.preferred_region:
        region_set.add(user.preferred_region.strip())

    clean_region = region.strip() if region and region.strip() and region.strip().lower() != "all" else None
    reg_q = clean_region.lower() if clean_region else None

    filtered_incidents = [
        i for i in pub_incidents if not reg_q or reg_q in i.region.lower() or reg_q in i.name.lower()
    ]
    filtered_warnings = [
        w
        for w in warnings
        if not reg_q or reg_q in w.area_summary.lower() or reg_q in w.title.lower()
    ]

    my_reports = (
        db.execute(select(CitizenReport).where(CitizenReport.user_id == user.id)).scalars().all()
    )
    pending_count = sum(1 for r in my_reports if r.review_status in {"PENDING", "UNDER_REVIEW"})

    ts_candidates: list[datetime] = []
    for w in warnings:
        if w.updated_at:
            ts_candidates.append(_as_utc(w.updated_at) or now)
    for i in pub_incidents:
        ts_candidates.append(_as_utc(i.latest_updated_at) or now)
    latest_ts = max(ts_candidates) if ts_candidates else None

    # Regional Wildfire Activity: only confirmed/publicly released incidents grouped by date
    date_counts: dict[str, int] = {}
    for inc in filtered_incidents:
        day = (_as_utc(inc.first_published_at) or now).strftime("%Y-%m-%d")
        date_counts[day] = date_counts.get(day, 0) + 1
    activity = [
        RegionalActivityPointOut(date=k, confirmed_incidents=v)
        for k, v in sorted(date_counts.items())
    ]

    return PublicDashboardSummaryOut(
        selected_region=clean_region,
        published_incidents_count=len(filtered_incidents),
        active_warnings_count=len(filtered_warnings),
        my_reports_total=len(my_reports),
        my_reports_pending=pending_count,
        latest_updated_at=latest_ts,
        available_regions=sorted(region_set),
        regional_activity=activity,
    )


def _report_to_public_out(db: Session, r: CitizenReport) -> PublicCitizenReportOut:
    related_ref: str | None = None
    if r.incident_id is not None:
        inc = db.get(Incident, r.incident_id)
        if inc is not None and _is_publicly_released_incident(inc, set()):
            related_ref = inc.incident_code

    raw_hist = r.review_history if isinstance(r.review_history, list) else []
    history: list[CitizenReportHistoryEntry] = []
    if raw_hist:
        for h in raw_hist:
            if isinstance(h, dict) and "status" in h and "timestamp" in h:
                history.append(
                    CitizenReportHistoryEntry(
                        status=str(h["status"]),
                        timestamp=str(h["timestamp"]),
                        note=str(h["note"]) if h.get("note") else None,
                    )
                )
    else:
        created_iso = (_as_utc(r.created_at) or datetime.now(UTC)).isoformat()
        history.append(
            CitizenReportHistoryEntry(
                status="PENDING",
                timestamp=created_iso,
                note="Observation submitted for operator review.",
            )
        )
        if r.review_status != "PENDING":
            rev_iso = (_as_utc(r.reviewed_at or r.updated_at or r.created_at) or datetime.now(UTC)).isoformat()
            history.append(
                CitizenReportHistoryEntry(
                    status=r.review_status,
                    timestamp=rev_iso,
                    note=r.admin_feedback,
                )
            )

    return PublicCitizenReportOut(
        id=r.id,
        reference=f"REP-{r.id}",
        category=r.category,
        note=r.note,
        region=r.region,
        location_label=r.location_label,
        observed_at=r.observed_at,
        contact_info=r.contact_info,
        attachment_name=r.attachment_name,
        attachment_data=r.attachment_data,
        reporter_lat=r.reporter_lat,
        reporter_lon=r.reporter_lon,
        review_status=r.review_status,
        admin_feedback=r.admin_feedback,
        reviewed_at=r.reviewed_at,
        updated_at=r.updated_at,
        related_incident_ref=related_ref,
        review_history=history,
        created_at=r.created_at,
    )


@router.get("/reports/mine", response_model=list[PublicCitizenReportOut])
def list_my_citizen_reports(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[PublicCitizenReportOut]:
    rows = (
        db.execute(
            select(CitizenReport)
            .where(CitizenReport.user_id == user.id)
            .order_by(CitizenReport.id.desc())
        )
        .scalars()
        .all()
    )
    return [_report_to_public_out(db, r) for r in rows]


@router.get("/reports/{report_id}", response_model=PublicCitizenReportOut)
def get_my_citizen_report(
    report_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicCitizenReportOut:
    rep = db.get(CitizenReport, report_id)
    if rep is None:
        raise HTTPException(status_code=404, detail="Report not found")
    if rep.user_id != user.id:
        raise HTTPException(status_code=403, detail="You can only view your own reports")
    return _report_to_public_out(db, rep)


@router.post(
    "/reports", response_model=PublicCitizenReportOut, status_code=status.HTTP_201_CREATED
)
def submit_public_citizen_report(
    req: PublicCitizenReportRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicCitizenReportOut:
    """Record a citizen observation safely; never auto-converts into a confirmed incident."""
    if (req.reporter_lat is None) != (req.reporter_lon is None):
        raise HTTPException(
            status_code=422, detail="Provide both latitude and longitude when specifying coordinates."
        )

    att_data = req.attachment_data
    att_name = req.attachment_name.strip() if req.attachment_name else None
    if att_data:
        if len(att_data) > MAX_ATTACHMENT_CHARS:
            raise HTTPException(status_code=422, detail="Attachment exceeds 1.5 MB limit.")
        if not att_data.startswith(ALLOWED_ATTACHMENT_PREFIXES):
            raise HTTPException(
                status_code=422, detail="Only PNG, JPEG, or WebP image attachments are supported."
            )

    clean_note = req.note.strip()
    clean_cat = req.category.strip()
    recent_dup = (
        db.execute(
            select(CitizenReport)
            .where(
                CitizenReport.user_id == user.id,
                CitizenReport.category == clean_cat,
                CitizenReport.note == clean_note,
            )
            .order_by(CitizenReport.id.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if recent_dup is not None:
        created_utc = _as_utc(recent_dup.created_at)
        if created_utc and (datetime.now(UTC) - created_utc) < timedelta(seconds=30):
            raise HTTPException(
                status_code=409,
                detail="This exact observation was just submitted. Please wait before resubmitting.",
            )

    now_ts = datetime.now(UTC)
    rep = CitizenReport(
        incident_id=None,
        user_id=user.id,
        category=clean_cat,
        confirms_fire=True,
        note=clean_note,
        region=req.region.strip() if req.region else None,
        location_label=req.location_label.strip() if req.location_label else None,
        observed_at=req.observed_at or now_ts,
        contact_info=req.contact_info.strip() if req.contact_info else None,
        attachment_name=att_name,
        attachment_data=att_data,
        reporter_lat=req.reporter_lat,
        reporter_lon=req.reporter_lon,
        review_status="PENDING",
        updated_at=now_ts,
        review_history=[
            {
                "status": "PENDING",
                "timestamp": now_ts.isoformat(),
                "note": "Submitted by citizen for operator verification.",
            }
        ],
    )
    db.add(rep)
    db.flush()
    db.add(
        Notification(
            user_id=None,
            target_role="ADMIN",
            incident_id=None,
            category="CITIZEN_REPORT",
            title=f"New Citizen Report (REP-{rep.id}): {rep.category}",
            message=clean_note[:180],
            severity="MEDIUM",
        )
    )
    record_audit_log(
        db,
        user=user,
        action="CITIZEN_REPORT_SUBMIT",
        resource_type="citizen_report",
        resource_id=str(rep.id),
    )
    db.commit()
    db.refresh(rep)
    event_broker.publish(
        "CITIZEN_REPORT_SUBMITTED",
        {"report_id": rep.id, "category": rep.category},
        target_roles={"ADMIN"},
    )
    return _report_to_public_out(db, rep)


@router.patch("/reports/{report_id}", response_model=PublicCitizenReportOut)
def update_my_citizen_report(
    report_id: int,
    req: PublicCitizenReportUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicCitizenReportOut:
    rep = db.get(CitizenReport, report_id)
    if rep is None:
        raise HTTPException(status_code=404, detail="Report not found")
    if rep.user_id != user.id:
        raise HTTPException(status_code=403, detail="You can only edit your own reports")
    if rep.review_status not in {"PENDING", "REVISION_REQUESTED"}:
        raise HTTPException(
            status_code=400, detail="Only pending or revision-requested reports can be updated"
        )
    if (req.reporter_lat is None) != (req.reporter_lon is None):
        raise HTTPException(
            status_code=422, detail="Provide both latitude and longitude when specifying coordinates."
        )

    if req.category is not None:
        rep.category = req.category.strip()
    if req.note is not None:
        rep.note = req.note.strip()
    if req.region is not None:
        rep.region = req.region.strip() or None
    if req.location_label is not None:
        rep.location_label = req.location_label.strip() or None
    if req.observed_at is not None:
        rep.observed_at = req.observed_at
    if req.contact_info is not None:
        rep.contact_info = req.contact_info.strip() or None
    if req.reporter_lat is not None and req.reporter_lon is not None:
        rep.reporter_lat = req.reporter_lat
        rep.reporter_lon = req.reporter_lon

    now_ts = datetime.now(UTC)
    rep.updated_at = now_ts
    if rep.review_status == "REVISION_REQUESTED":
        rep.review_status = "PENDING"
    hist = list(rep.review_history) if isinstance(rep.review_history, list) else []
    hist.append(
        {
            "status": rep.review_status,
            "timestamp": now_ts.isoformat(),
            "note": "Citizen updated observation details.",
        }
    )
    rep.review_history = hist
    db.commit()
    db.refresh(rep)
    return _report_to_public_out(db, rep)


@router.post("/reports/{report_id}/withdraw", response_model=PublicCitizenReportOut)
def withdraw_my_citizen_report(
    report_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicCitizenReportOut:
    rep = db.get(CitizenReport, report_id)
    if rep is None:
        raise HTTPException(status_code=404, detail="Report not found")
    if rep.user_id != user.id:
        raise HTTPException(status_code=403, detail="You can only withdraw your own reports")
    if rep.review_status not in {"PENDING", "REVISION_REQUESTED"}:
        raise HTTPException(
            status_code=400, detail="Reviewed or closed reports cannot be withdrawn"
        )
    now_ts = datetime.now(UTC)
    rep.review_status = "WITHDRAWN"
    rep.updated_at = now_ts
    hist = list(rep.review_history) if isinstance(rep.review_history, list) else []
    hist.append(
        {
            "status": "WITHDRAWN",
            "timestamp": now_ts.isoformat(),
            "note": "Withdrawn by reporting citizen.",
        }
    )
    rep.review_history = hist
    record_audit_log(
        db,
        user=user,
        action="CITIZEN_REPORT_WITHDRAW",
        resource_type="citizen_report",
        resource_id=str(rep.id),
    )
    db.commit()
    db.refresh(rep)
    return _report_to_public_out(db, rep)


def _warning_centroid(w: PublicWarning) -> tuple[float, float] | None:
    if not w.danger_geometry:
        return None
    try:
        c = shape(w.danger_geometry).centroid
        return float(c.y), float(c.x)
    except Exception:
        return None


def _parse_cookie_json(raw: str | None) -> dict | None:
    if not raw:
        return None
    try:
        data = json.loads(unquote(raw))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


@router.post("/alert-cookies")
def save_alert_cookies(
    req: AlertCookiesRequest,
    response: Response,
    _user: User = Depends(get_current_user),
) -> dict:
    """Persist saved location and/or monitored region preferences."""
    now_iso = datetime.now(UTC).isoformat()
    device_saved: dict | None = None
    search_saved: dict | None = None

    if req.device_lat is not None and req.device_lon is not None:
        device_saved = {
            "lat": round(req.device_lat, 5),
            "lon": round(req.device_lon, 5),
            "radius_km": req.device_radius_km,
            "source": req.device_source,
            "updated_at": now_iso,
        }
        response.set_cookie(
            key=DEVICE_COOKIE_NAME,
            value=quote(json.dumps(device_saved)),
            max_age=COOKIE_MAX_AGE_SECONDS,
            path="/",
            samesite="lax",
        )

    if req.search_label or (req.search_lat is not None and req.search_lon is not None):
        search_saved = {
            "label": (req.search_label or "").strip(),
            "lat": round(req.search_lat, 5) if req.search_lat is not None else None,
            "lon": round(req.search_lon, 5) if req.search_lon is not None else None,
            "radius_km": req.search_radius_km,
            "updated_at": now_iso,
        }
        response.set_cookie(
            key=SEARCH_COOKIE_NAME,
            value=quote(json.dumps(search_saved)),
            max_age=COOKIE_MAX_AGE_SECONDS,
            path="/",
            samesite="lax",
        )

    return {"device_cookie": device_saved, "search_area_cookie": search_saved}


@router.delete("/alert-cookies")
def clear_alert_cookies(
    response: Response,
    scope: str = Query(default="all"),
    _user: User = Depends(get_current_user),
) -> dict:
    """Clear stored saved location and/or monitored region preferences."""
    if scope in ("all", "device"):
        response.delete_cookie(key=DEVICE_COOKIE_NAME, path="/")
    if scope in ("all", "search"):
        response.delete_cookie(key=SEARCH_COOKIE_NAME, path="/")
    return {"cleared": scope}


@router.get("/matched-alerts", response_model=PublicMatchedAlertsOut)
def list_matched_public_alerts(
    request: Request,
    device_lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    device_lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    device_radius_km: float | None = Query(default=None, ge=5.0, le=500.0),
    search_label: str | None = Query(default=None, max_length=120),
    search_lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    search_lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    search_radius_km: float | None = Query(default=None, ge=5.0, le=500.0),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicMatchedAlertsOut:
    """Match active Admin-published warnings against saved location and monitored region."""
    dev_raw = _parse_cookie_json(request.cookies.get(DEVICE_COOKIE_NAME))
    sea_raw = _parse_cookie_json(request.cookies.get(SEARCH_COOKIE_NAME))

    device_cookie: DeviceLocationCookie | None = None
    if device_lat is not None and device_lon is not None:
        device_cookie = DeviceLocationCookie(
            lat=device_lat,
            lon=device_lon,
            radius_km=device_radius_km or 50.0,
            source="GPS",
        )
    elif dev_raw and "lat" in dev_raw and "lon" in dev_raw:
        device_cookie = DeviceLocationCookie(
            lat=float(dev_raw["lat"]),
            lon=float(dev_raw["lon"]),
            radius_km=float(dev_raw.get("radius_km", 50.0)),
            source=str(dev_raw.get("source", "GPS")),
            updated_at=dev_raw.get("updated_at"),
        )

    search_cookie: SearchAreaCookie | None = None
    if search_label is not None or (search_lat is not None and search_lon is not None):
        search_cookie = SearchAreaCookie(
            label=(search_label or "").strip(),
            lat=search_lat,
            lon=search_lon,
            radius_km=search_radius_km or 50.0,
        )
    elif sea_raw and (sea_raw.get("label") or ("lat" in sea_raw and sea_raw["lat"] is not None)):
        search_cookie = SearchAreaCookie(
            label=str(sea_raw.get("label", "")),
            lat=float(sea_raw["lat"]) if sea_raw.get("lat") is not None else None,
            lon=float(sea_raw["lon"]) if sea_raw.get("lon") is not None else None,
            radius_km=float(sea_raw.get("radius_km", 50.0)),
            updated_at=sea_raw.get("updated_at"),
        )

    now = datetime.now(UTC)
    rows = (
        db.execute(select(PublicWarning).where(PublicWarning.status == "PUBLISHED"))
        .scalars()
        .all()
    )
    active_warnings = _sort_warnings([w for w in rows if _is_active_published(w, now)])

    device_alerts: list[MatchedPublicWarningOut] = []
    search_alerts: list[MatchedPublicWarningOut] = []

    for w in active_warnings:
        centroid = _warning_centroid(w)
        if device_cookie is not None and centroid is not None:
            dist = round(
                _haversine_km(device_cookie.lat, device_cookie.lon, centroid[0], centroid[1]),
                1,
            )
            if dist <= device_cookie.radius_km:
                device_alerts.append(
                    MatchedPublicWarningOut(
                        warning=_to_public_out(w, now),
                        match_reason="DEVICE_LOCATION",
                        distance_km=dist,
                    )
                )

        if search_cookie is not None:
            matched = False
            dist_km: float | None = None
            if (
                search_cookie.lat is not None
                and search_cookie.lon is not None
                and centroid is not None
            ):
                dist_km = round(
                    _haversine_km(search_cookie.lat, search_cookie.lon, centroid[0], centroid[1]),
                    1,
                )
                if dist_km <= search_cookie.radius_km:
                    matched = True
            label_q = search_cookie.label.strip().lower()
            if label_q and (
                label_q in w.area_summary.lower()
                or label_q in w.title.lower()
                or label_q in w.public_message.lower()
            ):
                matched = True
            if matched:
                search_alerts.append(
                    MatchedPublicWarningOut(
                        warning=_to_public_out(w, now),
                        match_reason="SEARCH_AREA",
                        distance_km=dist_km,
                    )
                )

    return PublicMatchedAlertsOut(
        device_cookie=device_cookie,
        search_area_cookie=search_cookie,
        total_published_warnings=len(active_warnings),
        device_alerts=device_alerts,
        search_area_alerts=search_alerts,
    )
