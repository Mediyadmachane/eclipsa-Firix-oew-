from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.db.session import get_db
from app.engines.alerts import evaluate_alerts
from app.models import AlertLog
from app.schemas.phase4 import AlertLogOut, AlertStatsResponse

router = APIRouter(tags=["phase4-alerts"])
_require_admin = require_roles("ADMIN")
_require_ops = require_roles("ADMIN", "EMERGENCY_TEAM")


def _to_out(a: AlertLog) -> AlertLogOut:
    return AlertLogOut(
        id=a.id,
        incident_id=a.incident_id,
        incident_code=a.incident_code,
        alert_type=a.alert_type,
        zone_id=a.zone_id,
        severity=a.severity,
        status=a.status,
        suppression_reason=a.suppression_reason,
        suppressed_count=int(getattr(a, "suppressed_count", 0) or 0),
        acknowledged=bool(getattr(a, "acknowledged", False)),
        acknowledged_at=getattr(a, "acknowledged_at", None),
        resolved=bool(getattr(a, "resolved", False)),
        fingerprint=a.fingerprint,
        message=a.message,
        details=a.details,
        created_at=a.created_at,
    )


@router.post(
    "/alerts/evaluate",
    response_model=list[AlertLogOut],
    dependencies=[Depends(_require_admin)],
)
def trigger_alert_evaluation(
    incident_id: int | None = Query(default=None),
    now: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[AlertLogOut]:
    logs = evaluate_alerts(db, now=now, incident_id=incident_id)
    return [_to_out(a) for a in logs]


@router.get(
    "/alerts",
    response_model=list[AlertLogOut],
    dependencies=[Depends(_require_ops)],
)
def list_alerts(
    incident_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    alert_type: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[AlertLogOut]:
    stmt = select(AlertLog)
    if incident_id is not None:
        stmt = stmt.where(AlertLog.incident_id == incident_id)
    if status is not None:
        stmt = stmt.where(AlertLog.status == status.upper())
    if alert_type is not None:
        stmt = stmt.where(AlertLog.alert_type == alert_type.upper())

    rows = (
        db.execute(
            stmt.order_by(AlertLog.created_at.desc(), AlertLog.id.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [_to_out(a) for a in rows]


@router.get(
    "/alerts/stats",
    response_model=AlertStatsResponse,
    dependencies=[Depends(_require_ops)],
)
def get_alert_stats(db: Session = Depends(get_db)) -> AlertStatsResponse:
    rows = db.execute(select(AlertLog)).scalars().all()
    total = len(rows)
    sent = sum(1 for r in rows if r.status == "SENT")
    suppressed = sum(1 for r in rows if r.status == "SUPPRESSED")
    by_type: dict[str, dict[str, int]] = {}
    for r in rows:
        bucket = by_type.setdefault(r.alert_type, {"sent": 0, "suppressed": 0})
        if r.status == "SENT":
            bucket["sent"] += 1
        else:
            bucket["suppressed"] += 1
    rate = round((suppressed / total * 100.0) if total else 0.0, 2)
    unack_crit = sum(
        1
        for r in rows
        if r.status == "SENT"
        and not bool(getattr(r, "acknowledged", False))
        and not bool(getattr(r, "resolved", False))
        and r.severity in {"CRITICAL", "HIGH"}
    )
    return AlertStatsResponse(
        total=total,
        sent=sent,
        suppressed=suppressed,
        suppression_rate_pct=rate,
        unacknowledged_critical=unack_crit,
        by_type=by_type,
    )


@router.post(
    "/alerts/{alert_id}/acknowledge",
    response_model=AlertLogOut,
    dependencies=[Depends(_require_ops)],
)
def acknowledge_alert(alert_id: int, db: Session = Depends(get_db)) -> AlertLogOut:
    row = db.get(AlertLog, alert_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    row.acknowledged = True
    if row.acknowledged_at is None:
        row.acknowledged_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    return _to_out(row)


@router.post(
    "/alerts/{alert_id}/resolve",
    response_model=AlertLogOut,
    dependencies=[Depends(_require_ops)],
)
def resolve_alert(alert_id: int, db: Session = Depends(get_db)) -> AlertLogOut:
    row = db.get(AlertLog, alert_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    row.acknowledged = True
    if row.acknowledged_at is None:
        row.acknowledged_at = datetime.now(UTC)
    row.resolved = True
    db.commit()
    db.refresh(row)
    return _to_out(row)
