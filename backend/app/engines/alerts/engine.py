from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import AlertLog, AlertState, Incident, ThreatAssessment

_SEVERITY_RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
_ETI_BAND_RANK = {"MONITOR": 1, "WARNING": 2, "CRITICAL": 3, "IMPACT": 4}


def _hash_fp(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _eti_band(threat: ThreatAssessment, cfg: Settings) -> str:
    if threat.intersects_now or (threat.eti_hours is not None and threat.eti_hours <= 0.0):
        return "IMPACT"
    if threat.eti_hours is not None and threat.eti_hours <= cfg.ALERT_ETI_CRITICAL_HOURS:
        return "CRITICAL"
    if threat.eti_hours is not None and threat.eti_hours <= cfg.ALERT_ETI_WARNING_HOURS:
        return "WARNING"
    return "MONITOR"


def _get_state(db: Session, incident_id: int, alert_type: str, zone_key: str) -> AlertState | None:
    return db.execute(
        select(AlertState).where(
            AlertState.incident_id == incident_id,
            AlertState.alert_type == alert_type,
            AlertState.zone_key == zone_key,
        )
    ).scalar_one_or_none()


def _record_suppressed(
    db: Session,
    *,
    state: AlertState | None,
    incident_id: int,
    alert_type: str,
    zone_id: str | None,
) -> None:
    """Increment suppression counters on AlertState and the latest matching SENT AlertLog."""
    if state is not None:
        state.suppressed_count = int(state.suppressed_count or 0) + 1
    stmt = (
        select(AlertLog)
        .where(
            AlertLog.incident_id == incident_id,
            AlertLog.alert_type == alert_type,
            AlertLog.status == "SENT",
        )
        .order_by(AlertLog.id.desc())
        .limit(1)
    )
    if zone_id is not None:
        stmt = stmt.where(AlertLog.zone_id == zone_id)
    latest_sent = db.execute(stmt).scalar_one_or_none()
    if latest_sent is not None:
        latest_sent.suppressed_count = int(latest_sent.suppressed_count or 0) + 1


def emit_operational_alert(
    db: Session,
    *,
    incident: Incident,
    alert_type: str,
    zone_key: str,
    severity: str,
    message: str,
    details: dict | None = None,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> AlertLog:
    """Emit UAV or ground-team dispatch alerts with independent per-channel deduplication."""
    cfg = settings or get_settings()
    eval_time = _ensure_utc(now or datetime.now(UTC))
    cooldown = timedelta(minutes=cfg.ALERT_COOLDOWN_MINUTES)
    fp = _hash_fp(f"OP:{alert_type}:{incident.incident_code}:{zone_key}")
    state = _get_state(db, incident.id, alert_type, zone_key)

    if state is not None and state.last_fingerprint == fp:
        within_cd = (eval_time - _ensure_utc(state.last_notified_at)) < cooldown
        if within_cd:
            _record_suppressed(
                db,
                state=state,
                incident_id=incident.id,
                alert_type=alert_type,
                zone_id=zone_key if zone_key != "__INCIDENT__" else None,
            )
            log = AlertLog(
                incident_id=incident.id,
                incident_code=incident.incident_code,
                alert_type=alert_type,
                zone_id=zone_key if zone_key != "__INCIDENT__" else None,
                severity=severity,
                status="SUPPRESSED",
                suppression_reason="duplicate_operational_dispatch_within_cooldown",
                fingerprint=fp,
                message=f"Suppressed duplicate {alert_type} for {incident.incident_code}.",
                details=details or {},
                created_at=eval_time,
            )
            db.add(log)
            db.flush()
            return log

    if state is None:
        state = AlertState(
            incident_id=incident.id,
            alert_type=alert_type,
            zone_key=zone_key,
            last_fingerprint=fp,
            last_notified_at=eval_time,
            last_severity=severity,
            suppressed_count=0,
        )
        db.add(state)
    else:
        state.last_fingerprint = fp
        state.last_notified_at = eval_time
        state.last_severity = severity
        state.suppressed_count = 0

    log = AlertLog(
        incident_id=incident.id,
        incident_code=incident.incident_code,
        alert_type=alert_type,
        zone_id=zone_key if zone_key != "__INCIDENT__" else None,
        severity=severity,
        status="SENT",
        suppression_reason=None,
        suppressed_count=0,
        fingerprint=fp,
        message=message,
        details=details or {},
        created_at=eval_time,
    )
    db.add(log)
    db.flush()
    return log


def evaluate_alerts(
    db: Session,
    now: datetime | None = None,
    incident_id: int | None = None,
    settings: Settings | None = None,
) -> list[AlertLog]:
    """Evaluate NEW_THREAT, ESCALATION, and GEOFENCE_THREAT with stateful deduplication."""
    cfg = settings or get_settings()
    eval_time = _ensure_utc(now or datetime.now(UTC))
    cooldown = timedelta(minutes=cfg.ALERT_COOLDOWN_MINUTES)

    stmt = select(Incident)
    if incident_id is not None:
        stmt = stmt.where(Incident.id == incident_id)
    incidents = db.execute(stmt.order_by(Incident.id.asc())).scalars().all()

    emitted: list[AlertLog] = []

    for inc in incidents:
        # 1. NEW_THREAT
        new_fp = _hash_fp(f"NEW:{inc.incident_code}")
        new_state = _get_state(db, inc.id, "NEW_THREAT", "__INCIDENT__")
        if new_state is None:
            db.add(
                AlertState(
                    incident_id=inc.id,
                    alert_type="NEW_THREAT",
                    zone_key="__INCIDENT__",
                    last_fingerprint=new_fp,
                    last_notified_at=eval_time,
                    last_area_km2=inc.area_km2,
                    last_frp_mw=inc.total_frp_mw,
                    last_severity=inc.severity,
                )
            )
            log = AlertLog(
                incident_id=inc.id,
                incident_code=inc.incident_code,
                alert_type="NEW_THREAT",
                zone_id=None,
                severity=inc.severity,
                status="SENT",
                suppression_reason=None,
                fingerprint=new_fp,
                message=(
                    f"New active wildfire incident {inc.incident_code} detected "
                    f"(est. area {inc.area_km2:.2f} km2, FRP {inc.total_frp_mw:.1f} MW)."
                ),
                details={
                    "area_km2": inc.area_km2,
                    "total_frp_mw": inc.total_frp_mw,
                    "boundary_status": inc.boundary_status,
                },
                created_at=eval_time,
            )
            db.add(log)
            emitted.append(log)
        else:
            _record_suppressed(
                db,
                state=new_state,
                incident_id=inc.id,
                alert_type="NEW_THREAT",
                zone_id=None,
            )
            log = AlertLog(
                incident_id=inc.id,
                incident_code=inc.incident_code,
                alert_type="NEW_THREAT",
                zone_id=None,
                severity=inc.severity,
                status="SUPPRESSED",
                suppression_reason="incident_already_notified",
                fingerprint=new_fp,
                message=f"Suppressed duplicate NEW_THREAT for {inc.incident_code}.",
                details={"area_km2": inc.area_km2, "total_frp_mw": inc.total_frp_mw},
                created_at=eval_time,
            )
            db.add(log)
            emitted.append(log)

        # 2. ESCALATION (compare against baseline from ESCALATION or NEW_THREAT state)
        esc_state = _get_state(db, inc.id, "ESCALATION", "__INCIDENT__")
        baseline = esc_state or _get_state(db, inc.id, "NEW_THREAT", "__INCIDENT__")
        esc_fp = _hash_fp(f"ESC:{inc.severity}:{inc.area_km2:.2f}:{inc.total_frp_mw:.1f}")

        if baseline is not None:
            base_area = baseline.last_area_km2 or 0.0
            base_frp = baseline.last_frp_mw or 0.0
            base_sev = baseline.last_severity or "LOW"
            area_pct = ((inc.area_km2 - base_area) / base_area * 100.0) if base_area > 0 else 0.0
            frp_pct = ((inc.total_frp_mw - base_frp) / base_frp * 100.0) if base_frp > 0 else 0.0
            sev_up = _SEVERITY_RANK.get(inc.severity, 1) > _SEVERITY_RANK.get(base_sev, 1)

            significant_change = (
                area_pct >= cfg.ALERT_ESCALATION_AREA_PCT
                or frp_pct >= cfg.ALERT_ESCALATION_FRP_PCT
                or sev_up
            )
            if significant_change:
                if esc_state is None:
                    db.add(
                        AlertState(
                            incident_id=inc.id,
                            alert_type="ESCALATION",
                            zone_key="__INCIDENT__",
                            last_fingerprint=esc_fp,
                            last_notified_at=eval_time,
                            last_area_km2=inc.area_km2,
                            last_frp_mw=inc.total_frp_mw,
                            last_severity=inc.severity,
                        )
                    )
                else:
                    esc_state.last_fingerprint = esc_fp
                    esc_state.last_notified_at = eval_time
                    esc_state.last_area_km2 = inc.area_km2
                    esc_state.last_frp_mw = inc.total_frp_mw
                    esc_state.last_severity = inc.severity
                    esc_state.suppressed_count = 0

                triggers = []
                if area_pct >= cfg.ALERT_ESCALATION_AREA_PCT:
                    triggers.append(f"area +{area_pct:.1f}%")
                if frp_pct >= cfg.ALERT_ESCALATION_FRP_PCT:
                    triggers.append(f"FRP +{frp_pct:.1f}%")
                if sev_up:
                    triggers.append(f"severity {base_sev}->{inc.severity}")

                log = AlertLog(
                    incident_id=inc.id,
                    incident_code=inc.incident_code,
                    alert_type="ESCALATION",
                    zone_id=None,
                    severity=inc.severity,
                    status="SENT",
                    suppression_reason=None,
                    fingerprint=esc_fp,
                    message=f"Incident {inc.incident_code} escalated ({', '.join(triggers)}).",
                    details={
                        "area_delta_pct": round(area_pct, 2),
                        "frp_delta_pct": round(frp_pct, 2),
                        "severity": inc.severity,
                        "triggers": triggers,
                    },
                    created_at=eval_time,
                )
                db.add(log)
                emitted.append(log)
            elif esc_state is not None or new_state is not None:
                # Only log suppression on repeat evaluations (not on brand-new t0 evaluation)
                if new_state is not None:
                    _record_suppressed(
                        db,
                        state=esc_state or baseline,
                        incident_id=inc.id,
                        alert_type="ESCALATION" if esc_state is not None else "NEW_THREAT",
                        zone_id=None,
                    )
                    within_cd = (eval_time - _ensure_utc(baseline.last_notified_at)) < cooldown
                    reason = (
                        "below_escalation_threshold_within_cooldown"
                        if within_cd
                        else "below_escalation_threshold"
                    )
                    log = AlertLog(
                        incident_id=inc.id,
                        incident_code=inc.incident_code,
                        alert_type="ESCALATION",
                        zone_id=None,
                        severity=inc.severity,
                        status="SUPPRESSED",
                        suppression_reason=reason,
                        fingerprint=esc_fp,
                        message=(
                            f"Suppressed ESCALATION for {inc.incident_code}: "
                            f"area +{area_pct:.1f}%, FRP +{frp_pct:.1f}%."
                        ),
                        details={
                            "area_delta_pct": round(area_pct, 2),
                            "frp_delta_pct": round(frp_pct, 2),
                        },
                        created_at=eval_time,
                    )
                    db.add(log)
                    emitted.append(log)

        # 3. GEOFENCE_THREAT
        threats = (
            db.execute(select(ThreatAssessment).where(ThreatAssessment.incident_id == inc.id))
            .scalars()
            .all()
        )
        for th in threats:
            is_threatened = bool(th.intersects_now or th.intersects_6h or th.eti_hours is not None)
            if not is_threatened:
                continue

            band = _eti_band(th, cfg)
            eti_bucket = round(th.eti_hours, 1) if th.eti_hours is not None else None
            gf_fp = _hash_fp(f"GF:{th.zone_id}:{band}:{eti_bucket}")
            gf_state = _get_state(db, inc.id, "GEOFENCE_THREAT", th.zone_id)

            if gf_state is None:
                # Brand new threatened geofence -> alert immediately
                db.add(
                    AlertState(
                        incident_id=inc.id,
                        alert_type="GEOFENCE_THREAT",
                        zone_key=th.zone_id,
                        last_fingerprint=gf_fp,
                        last_notified_at=eval_time,
                        last_eti_hours=th.eti_hours,
                        last_eti_band=band,
                    )
                )
                eti_text = "IMPACTING NOW" if th.intersects_now else f"ETI {th.eti_hours:.2f}h"
                log = AlertLog(
                    incident_id=inc.id,
                    incident_code=inc.incident_code,
                    alert_type="GEOFENCE_THREAT",
                    zone_id=th.zone_id,
                    severity=th.priority,
                    status="SENT",
                    suppression_reason=None,
                    fingerprint=gf_fp,
                    message=(
                        f"Geofence {th.zone_name} ({th.zone_id}, {th.priority}) threatened by "
                        f"{inc.incident_code}: {eti_text} ({band})."
                    ),
                    details={
                        "zone_id": th.zone_id,
                        "priority": th.priority,
                        "eti_hours": th.eti_hours,
                        "band": band,
                        "distance_km": th.distance_km,
                    },
                    created_at=eval_time,
                )
                db.add(log)
                emitted.append(log)
            else:
                prev_rank = _ETI_BAND_RANK.get(gf_state.last_eti_band or "MONITOR", 1)
                curr_rank = _ETI_BAND_RANK.get(band, 1)
                crossed_threshold = curr_rank > prev_rank
                within_cd = (eval_time - _ensure_utc(gf_state.last_notified_at)) < cooldown

                if crossed_threshold or (not within_cd and gf_state.last_fingerprint != gf_fp):
                    gf_state.last_fingerprint = gf_fp
                    gf_state.last_notified_at = eval_time
                    gf_state.last_eti_hours = th.eti_hours
                    gf_state.last_eti_band = band
                    gf_state.suppressed_count = 0
                    log = AlertLog(
                        incident_id=inc.id,
                        incident_code=inc.incident_code,
                        alert_type="GEOFENCE_THREAT",
                        zone_id=th.zone_id,
                        severity=th.priority,
                        status="SENT",
                        suppression_reason=None,
                        fingerprint=gf_fp,
                        message=(
                            f"Geofence threat update for {th.zone_name} ({th.zone_id}): "
                            f"band {band}, ETI {th.eti_hours}h."
                        ),
                        details={
                            "zone_id": th.zone_id,
                            "eti_hours": th.eti_hours,
                            "band": band,
                            "crossed_threshold": crossed_threshold,
                        },
                        created_at=eval_time,
                    )
                    db.add(log)
                    emitted.append(log)
                else:
                    _record_suppressed(
                        db,
                        state=gf_state,
                        incident_id=inc.id,
                        alert_type="GEOFENCE_THREAT",
                        zone_id=th.zone_id,
                    )
                    reason = (
                        "unchanged_within_cooldown" if within_cd else "unchanged_geofence_threat"
                    )
                    log = AlertLog(
                        incident_id=inc.id,
                        incident_code=inc.incident_code,
                        alert_type="GEOFENCE_THREAT",
                        zone_id=th.zone_id,
                        severity=th.priority,
                        status="SUPPRESSED",
                        suppression_reason=reason,
                        fingerprint=gf_fp,
                        message=(f"Suppressed GEOFENCE_THREAT for {th.zone_id} ({reason})."),
                        details={"zone_id": th.zone_id, "eti_hours": th.eti_hours, "band": band},
                        created_at=eval_time,
                    )
                    db.add(log)
                    emitted.append(log)

    db.commit()
    for item in emitted:
        db.refresh(item)
    return emitted
