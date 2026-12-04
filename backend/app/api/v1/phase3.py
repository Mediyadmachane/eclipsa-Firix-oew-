from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from shapely.geometry import mapping
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import require_roles
from app.db.session import get_db
from app.engines.spread import compute_incident_spread_and_threats
from app.models import Incident
from app.schemas.phase3 import SpreadHorizonOut, SpreadResponse, ThreatOut, ThreatsResponse

router = APIRouter(
    tags=["phase3-spread"],
    dependencies=[Depends(require_roles("ADMIN", "EMERGENCY_TEAM"))],
)

_SPREAD_DISCLAIMER = (
    "Simplified operational spread projection (non-validated elliptical model). "
    "All cones are estimates, not verified fire perimeters."
)


@router.get("/incidents/{incident_id}/spread", response_model=SpreadResponse)
def get_incident_spread(
    incident_id: int,
    at_time: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
) -> SpreadResponse:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    cfg = get_settings()
    _, projections, _ = compute_incident_spread_and_threats(db, inc, at_time=at_time, settings=cfg)
    return SpreadResponse(
        incident_id=inc.id,
        incident_code=inc.incident_code,
        bearing_convention=cfg.WIND_BEARING_CONVENTION,
        model_disclaimer=_SPREAD_DISCLAIMER,
        horizons=[
            SpreadHorizonOut(
                horizon_hours=p.horizon_hours,
                reference_time=p.reference_time,
                grid_id=p.grid_id,
                wind_speed_kmh=p.wind_speed_kmh,
                wind_bearing_deg=p.wind_bearing_deg,
                downwind_bearing_deg=p.downwind_bearing_deg,
                terrain_slope_deg=p.terrain_slope_deg,
                fuel_dryness_index=p.fuel_dryness_index,
                spread_rate_kmh=p.spread_rate_kmh,
                length_to_breadth=p.length_to_breadth,
                head_distance_km=p.head_distance_km,
                backing_distance_km=p.backing_distance_km,
                area_km2=p.area_km2,
                boundary_status=p.boundary_status,
                geometry=mapping(p.geom),
            )
            for p in projections
        ],
    )


@router.get("/incidents/{incident_id}/threats", response_model=ThreatsResponse)
def get_incident_threats(
    incident_id: int,
    at_time: datetime | None = Query(default=None),
    only_at_risk: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> ThreatsResponse:
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    _, _, threats = compute_incident_spread_and_threats(db, inc, at_time=at_time)
    items = [
        ThreatOut(
            zone_id=t.zone_id,
            zone_name=t.zone_name,
            priority=t.priority,
            priority_rank=t.priority_rank,
            intersects_now=t.intersects_now,
            intersects_1h=t.intersects_1h,
            intersects_3h=t.intersects_3h,
            intersects_6h=t.intersects_6h,
            distance_km=t.distance_km,
            eti_hours=t.eti_hours,
            downwind_bearing_deg=t.downwind_bearing_deg,
            spread_rate_kmh=t.spread_rate_kmh,
            is_at_risk=bool(t.eti_hours is not None or t.intersects_now or t.intersects_6h),
        )
        for t in threats
    ]
    if only_at_risk:
        items = [x for x in items if x.is_at_risk]
    return ThreatsResponse(incident_id=inc.id, incident_code=inc.incident_code, threats=items)
