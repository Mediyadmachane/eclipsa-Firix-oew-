from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user, record_audit_log
from app.db.session import get_db
from app.models import CitizenReport, Notification, PublicWarning, User
from app.schemas.phase10 import (
    PublicCitizenReportOut,
    PublicCitizenReportRequest,
    PublicWarningOut,
)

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
