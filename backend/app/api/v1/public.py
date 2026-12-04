from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from shapely.geometry import shape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.realtime import event_broker
from app.core.security import get_current_user, record_audit_log
from app.db.session import get_db
from app.models import CitizenReport, Notification, PublicWarning, User
from app.schemas.phase10 import (
    AlertCookiesRequest,
    DeviceLocationCookie,
    MatchedPublicWarningOut,
    PublicCitizenReportOut,
    PublicCitizenReportRequest,
    PublicMatchedAlertsOut,
    PublicWarningOut,
    SearchAreaCookie,
)

DEVICE_COOKIE_NAME = "oew_device_location"
SEARCH_COOKIE_NAME = "oew_search_area"
COOKIE_MAX_AGE_SECONDS = 30 * 24 * 3600

router = APIRouter(prefix="/public", tags=["phase10-public"])


def _is_active_published(w: PublicWarning, now: datetime) -> bool:
    if w.status != "PUBLISHED":
        return False
    if w.expires_at is None:
        return True
    exp = w.expires_at.replace(tzinfo=UTC) if w.expires_at.tzinfo is None else w.expires_at
    return exp > now


def _to_public_out(w: PublicWarning) -> PublicWarningOut:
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


@router.get("/warnings", response_model=list[PublicWarningOut])
def list_published_warnings(
    _user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[PublicWarningOut]:
    """Return ONLY admin-approved published warnings (never raw thermal or UAV data)."""
    now = datetime.now(UTC)
    rows = (
        db.execute(
            select(PublicWarning)
            .where(PublicWarning.status == "PUBLISHED")
            .order_by(PublicWarning.published_at.desc(), PublicWarning.id.desc())
        )
        .scalars()
        .all()
    )
    return [_to_public_out(w) for w in rows if _is_active_published(w, now)]


@router.get("/warnings/{warning_id}", response_model=PublicWarningOut)
def get_published_warning(
    warning_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicWarningOut:
    now = datetime.now(UTC)
    w = db.get(PublicWarning, warning_id)
    if w is None or not _is_active_published(w, now):
        raise HTTPException(status_code=404, detail="Published public warning not found")
    return _to_public_out(w)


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
    for w in rows:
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
    return [
        PublicCitizenReportOut(
            id=r.id,
            category=r.category,
            note=r.note,
            reporter_lat=r.reporter_lat,
            reporter_lon=r.reporter_lon,
            review_status=r.review_status,
            admin_feedback=r.admin_feedback,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post(
    "/reports", response_model=PublicCitizenReportOut, status_code=status.HTTP_201_CREATED
)
def submit_public_citizen_report(
    req: PublicCitizenReportRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PublicCitizenReportOut:
    """Record a citizen observation safely; never auto-converts into a confirmed incident."""
    rep = CitizenReport(
        incident_id=None,
        user_id=user.id,
        category=req.category.strip(),
        confirms_fire=True,
        note=req.note.strip(),
        reporter_lat=req.reporter_lat,
        reporter_lon=req.reporter_lon,
        review_status="PENDING",
    )
    db.add(rep)
    db.flush()
    db.add(
        Notification(
            target_role="ADMIN",
            incident_id=None,
            category="CITIZEN_REPORT",
            title=f"New Citizen Report: {rep.category}",
            message=req.note.strip()[:180],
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
    return PublicCitizenReportOut(
        id=rep.id,
        category=rep.category,
        note=rep.note,
        reporter_lat=rep.reporter_lat,
        reporter_lon=rep.reporter_lon,
        review_status=rep.review_status,
        admin_feedback=rep.admin_feedback,
        created_at=rep.created_at,
    )


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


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
    """Persist device location and/or search area preferences into browser cookies."""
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
    """Clear stored device location and/or search area cookies."""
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
    """Match active Admin-published warnings against device location and search area cookies."""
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
        db.execute(
            select(PublicWarning)
            .where(PublicWarning.status == "PUBLISHED")
            .order_by(PublicWarning.published_at.desc(), PublicWarning.id.desc())
        )
        .scalars()
        .all()
    )
    active_warnings = [w for w in rows if _is_active_published(w, now)]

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
                        warning=_to_public_out(w),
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
                        warning=_to_public_out(w),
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
