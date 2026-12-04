from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.db.session import get_db
from app.engines.uav.adaptation import process_injected_event
from app.schemas.phase5 import DecisionLogOut
from app.schemas.phase6 import EventInjectionRequest, EventInjectionResponse

router = APIRouter(tags=["phase6-adaptation"], dependencies=[Depends(require_roles("ADMIN"))])


@router.post("/events/inject", response_model=EventInjectionResponse)
def inject_event(
    req: EventInjectionRequest, db: Session = Depends(get_db)
) -> EventInjectionResponse:
    if not (req.synthetic_detections or req.wind_override or req.depot_update):
        raise HTTPException(
            status_code=422,
            detail="Provide at least one of synthetic_detections, wind_override, or depot_update",
        )
    try:
        result = process_injected_event(
            db,
            synthetic_detections=(
                [d.model_dump() for d in req.synthetic_detections]
                if req.synthetic_detections
                else None
            ),
            wind_override=req.wind_override.model_dump() if req.wind_override else None,
            depot_update=req.depot_update.model_dump() if req.depot_update else None,
            event_time=req.event_time,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return EventInjectionResponse(
        trigger=result["trigger"],
        event_time=result["event_time"],
        incidents_recomputed=result["incidents_recomputed"],
        alerts_sent=result["alerts_sent"],
        alerts_suppressed=result["alerts_suppressed"],
        decisions=[
            DecisionLogOut(
                id=d.id,
                mission_id=d.mission_id,
                incident_id=d.incident_id,
                decision=d.decision,
                reason=d.reason,
                details=d.details,
                created_at=d.created_at,
            )
            for d in result["decisions"]
        ],
    )
