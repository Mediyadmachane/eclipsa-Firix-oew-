from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from shapely.geometry import mapping
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.db.session import get_db
from app.engines.fire import classify_detections, cluster_and_build_incidents
from app.models import HeatSource, Incident, IncidentSnapshot
from app.schemas.phase2 import (
    DetectPipelineResult,
    HeatSourceOut,
    IncidentOut,
    IncidentSnapshotOut,
)

router = APIRouter(tags=["phase2-fire"])
_require_admin = require_roles("ADMIN")
_require_ops = require_roles("ADMIN", "EMERGENCY_TEAM")


def _incident_to_out(inc: Incident) -> IncidentOut:
    return IncidentOut(
        id=inc.id,
        incident_code=inc.incident_code,
        name=inc.name,
        status=inc.status,
        severity=inc.severity,
        boundary_status=inc.boundary_status,
        centroid_lat=inc.centroid_lat,
        centroid_lon=inc.centroid_lon,
        area_km2=inc.area_km2,
        detection_count=inc.detection_count,
        total_frp_mw=inc.total_frp_mw,
        max_frp_mw=inc.max_frp_mw,
        first_seen=inc.first_seen,
        last_seen=inc.last_seen,
        eonet_event_id=inc.eonet_event_id,
        eonet_match_distance_km=inc.eonet_match_distance_km,
        eonet_boundary_status=inc.eonet_boundary_status,
        lifecycle_state=getattr(inc, "lifecycle_state", "DETECTED") or "DETECTED",
        evidence_breakdown=getattr(inc, "evidence_breakdown", None) or {},
        citizen_yes_count=int(getattr(inc, "citizen_yes_count", 0) or 0),
        citizen_no_count=int(getattr(inc, "citizen_no_count", 0) or 0),
        geometry=mapping(inc.footprint_geom),
    )


@router.post(
    "/pipelines/detect",
    response_model=DetectPipelineResult,
    dependencies=[Depends(_require_admin)],
)
def run_detection_pipeline(db: Session = Depends(get_db)) -> DetectPipelineResult:
    summary = classify_detections(db)
    incidents = cluster_and_build_incidents(db)
    return DetectPipelineResult(
        total_detections=summary.total,
        stationary=summary.stationary,
        noise=summary.noise,
        wildfire_candidates=summary.wildfire_candidates,
        heat_sources_found=summary.heat_sources_found,
        incidents_found=len(incidents),
    )


@router.get(
    "/incidents",
    response_model=list[IncidentOut],
    dependencies=[Depends(_require_ops)],
)
def list_incidents(
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[IncidentOut]:
    stmt = select(Incident)
    if status:
        stmt = stmt.where(Incident.status == status)
    if severity:
        stmt = stmt.where(Incident.severity == severity)
    rows = (
        db.execute(stmt.order_by(Incident.total_frp_mw.desc(), Incident.id.asc())).scalars().all()
    )
    return [_incident_to_out(r) for r in rows]


@router.get(
    "/incidents/{incident_id}",
    response_model=IncidentOut,
    dependencies=[Depends(_require_ops)],
)
def get_incident(incident_id: int, db: Session = Depends(get_db)) -> IncidentOut:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return _incident_to_out(inc)


@router.get(
    "/incidents/{incident_id}/history",
    response_model=list[IncidentSnapshotOut],
    dependencies=[Depends(_require_ops)],
)
def get_incident_history(
    incident_id: int, db: Session = Depends(get_db)
) -> list[IncidentSnapshotOut]:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    snaps = (
        db.execute(
            select(IncidentSnapshot)
            .where(IncidentSnapshot.incident_id == incident_id)
            .order_by(IncidentSnapshot.window_start.asc())
        )
        .scalars()
        .all()
    )
    return [
        IncidentSnapshotOut(
            id=s.id,
            window_start=s.window_start,
            window_end=s.window_end,
            centroid_lat=s.centroid_lat,
            centroid_lon=s.centroid_lon,
            area_km2=s.area_km2,
            detection_count=s.detection_count,
            total_frp_mw=s.total_frp_mw,
            max_frp_mw=s.max_frp_mw,
            area_delta_pct=s.area_delta_pct,
            centroid_drift_km=s.centroid_drift_km,
            frp_delta_pct=s.frp_delta_pct,
            trend=s.trend,
            geometry=mapping(s.footprint_geom),
        )
        for s in snaps
    ]


@router.get(
    "/heat-sources",
    response_model=list[HeatSourceOut],
    dependencies=[Depends(_require_ops)],
)
def list_heat_sources(db: Session = Depends(get_db)) -> list[HeatSourceOut]:
    rows = db.execute(select(HeatSource).order_by(HeatSource.id.asc())).scalars().all()
    return [
        HeatSourceOut(
            id=h.id,
            source_key=h.source_key,
            centroid_lat=h.centroid_lat,
            centroid_lon=h.centroid_lon,
            detection_count=h.detection_count,
            distinct_days=h.distinct_days,
            distinct_passes=h.distinct_passes,
            mean_frp_mw=h.mean_frp_mw,
            frp_cv=h.frp_cv,
            first_seen=h.first_seen,
            last_seen=h.last_seen,
            reasons=h.reasons,
            geometry=mapping(h.geom),
        )
        for h in rows
    ]
