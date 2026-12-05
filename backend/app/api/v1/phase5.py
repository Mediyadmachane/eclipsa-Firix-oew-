from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.security import authenticate_ws_token, require_roles
from app.db.session import get_db
from app.engines.alerts import emit_operational_alert
from app.engines.uav import (
    abort_mission,
    create_mission_from_plan,
    plan_uav_mission,
    start_mission,
    step_mission,
)
from app.models import DecisionLog, Incident, UavDepot, UavMission
from app.schemas.phase5 import (
    DecisionLogOut,
    MissionPlanPreview,
    MissionPlanRequest,
    TelemetryTickRequest,
    UavMissionOut,
)

router = APIRouter(tags=["phase5-uav"], dependencies=[Depends(require_roles("ADMIN"))])
ws_router = APIRouter(tags=["phase5-uav-ws"])


def _resolve_depot(db: Session, depot_ref: str | int) -> UavDepot:
    depot = None
    if isinstance(depot_ref, int) or (isinstance(depot_ref, str) and depot_ref.isdigit()):
        depot = db.get(UavDepot, int(depot_ref))
    if depot is None:
        depot = db.execute(
            select(UavDepot).where(UavDepot.depot_id == str(depot_ref))
        ).scalar_one_or_none()
    if depot is None:
        raise HTTPException(status_code=404, detail=f"Depot '{depot_ref}' not found")
    return depot


def _mission_to_out(m: UavMission) -> UavMissionOut:
    return UavMissionOut(
        id=m.id,
        mission_code=m.mission_code,
        incident_id=m.incident_id,
        depot_id=m.depot_id,
        depot_code=m.depot_code,
        status=m.status,
        feasibility_status=m.feasibility_status,
        coverage_type=m.coverage_type,
        reasons=m.reasons,
        waypoints=m.waypoints,
        planned_distance_km=m.planned_distance_km,
        planned_duration_min=m.planned_duration_min,
        estimated_battery_used_pct=m.estimated_battery_used_pct,
        planned_coverage_pct=m.planned_coverage_pct,
        current_lat=m.current_lat,
        current_lon=m.current_lon,
        current_heading_deg=m.current_heading_deg,
        current_ground_speed_kmh=m.current_ground_speed_kmh,
        current_battery_pct=m.current_battery_pct,
        current_waypoint_idx=m.current_waypoint_idx,
        current_phase=m.current_phase,
        achieved_coverage_pct=m.achieved_coverage_pct,
        wind_speed_kmh=m.wind_speed_kmh,
        downwind_bearing_deg=m.downwind_bearing_deg,
        headwind_kmh=m.headwind_kmh,
        crosswind_kmh=m.crosswind_kmh,
        trail=m.trail,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def _telemetry_payload(m: UavMission) -> dict:
    return {
        "mission_id": m.id,
        "mission_code": m.mission_code,
        "status": m.status,
        "phase": m.current_phase,
        "lat": m.current_lat,
        "lon": m.current_lon,
        "heading_deg": m.current_heading_deg,
        "ground_speed_kmh": m.current_ground_speed_kmh,
        "battery_pct": m.current_battery_pct,
        "wind_speed_kmh": m.wind_speed_kmh,
        "downwind_bearing_deg": m.downwind_bearing_deg,
        "headwind_kmh": m.headwind_kmh,
        "crosswind_kmh": m.crosswind_kmh,
        "coverage_pct": m.achieved_coverage_pct,
        "waypoint_idx": m.current_waypoint_idx,
        "trail": m.trail,
        "simulated": True,
    }


@router.post("/uav/plan", response_model=MissionPlanPreview)
def preview_uav_plan(req: MissionPlanRequest, db: Session = Depends(get_db)) -> MissionPlanPreview:
    inc = db.get(Incident, req.incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    depot = _resolve_depot(db, req.depot_id)
    plan = plan_uav_mission(db, inc, depot, at_time=req.at_time)
    return MissionPlanPreview(
        incident_id=inc.id,
        depot_id=depot.depot_id,
        feasible=plan.feasible,
        feasibility_status=plan.feasibility_status,
        coverage_type=plan.coverage_type,
        reasons=plan.reasons,
        planned_distance_km=plan.planned_distance_km,
        planned_duration_min=plan.planned_duration_min,
        estimated_battery_used_pct=plan.estimated_battery_used_pct,
        planned_coverage_pct=plan.planned_coverage_pct,
        wind_speed_kmh=plan.wind_speed_kmh,
        downwind_bearing_deg=plan.downwind_bearing_deg,
        waypoints=plan.waypoints,
    )


@router.post("/uav/missions", response_model=UavMissionOut)
def create_uav_mission(req: MissionPlanRequest, db: Session = Depends(get_db)) -> UavMissionOut:
    inc = db.get(Incident, req.incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    depot = _resolve_depot(db, req.depot_id)
    plan = plan_uav_mission(db, inc, depot, at_time=req.at_time)
    code = f"MSN-{inc.incident_code}-{uuid.uuid4().hex[:6].upper()}"
    mission = create_mission_from_plan(db, inc.id, depot, plan, code)
    return _mission_to_out(mission)


@router.get("/uav/missions", response_model=list[UavMissionOut])
def list_uav_missions(db: Session = Depends(get_db)) -> list[UavMissionOut]:
    rows = db.execute(select(UavMission).order_by(UavMission.id.desc())).scalars().all()
    return [_mission_to_out(m) for m in rows]


@router.get("/uav/missions/{mission_id}", response_model=UavMissionOut)
def get_uav_mission(mission_id: int, db: Session = Depends(get_db)) -> UavMissionOut:
    m = db.get(UavMission, mission_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    return _mission_to_out(m)


@router.post("/uav/missions/{mission_id}/start", response_model=UavMissionOut)
def start_uav_mission(mission_id: int, db: Session = Depends(get_db)) -> UavMissionOut:
    m = db.get(UavMission, mission_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    try:
        updated = start_mission(db, m)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    inc = db.get(Incident, updated.incident_id)
    if inc is not None:
        if (inc.lifecycle_state or "DETECTED") == "DETECTED":
            inc.lifecycle_state = "UNDER_VERIFICATION"
        emit_operational_alert(
            db,
            incident=inc,
            alert_type="UAV_DISPATCH",
            zone_key=updated.depot_code,
            severity=inc.severity,
            message=(
                f"[SIMULATED] UAV {updated.mission_code} dispatched from {updated.depot_code} "
                f"to inspect {inc.incident_code}."
            ),
            details={
                "mission_id": updated.id,
                "mission_code": updated.mission_code,
                "simulated": True,
            },
        )
        db.commit()
    return _mission_to_out(updated)


@router.post("/uav/missions/{mission_id}/abort", response_model=UavMissionOut)
def abort_uav_mission(mission_id: int, db: Session = Depends(get_db)) -> UavMissionOut:
    m = db.get(UavMission, mission_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    updated = abort_mission(db, m)
    return _mission_to_out(updated)


@router.post("/uav/missions/{mission_id}/tick", response_model=UavMissionOut)
def tick_uav_mission(
    mission_id: int, req: TelemetryTickRequest, db: Session = Depends(get_db)
) -> UavMissionOut:
    m = db.get(UavMission, mission_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    updated = step_mission(db, m, sim_seconds=req.sim_seconds)
    return _mission_to_out(updated)


@router.get("/uav/decisions", response_model=list[DecisionLogOut])
def list_uav_decisions(
    mission_id: int | None = None, db: Session = Depends(get_db)
) -> list[DecisionLogOut]:
    stmt = select(DecisionLog)
    if mission_id is not None:
        stmt = stmt.where(DecisionLog.mission_id == mission_id)
    rows = db.execute(stmt.order_by(DecisionLog.id.desc()).limit(200)).scalars().all()
    return [
        DecisionLogOut(
            id=r.id,
            mission_id=r.mission_id,
            incident_id=r.incident_id,
            decision=r.decision,
            reason=r.reason,
            details=r.details,
            created_at=r.created_at,
        )
        for r in rows
    ]


@ws_router.get("/uav/missions/{mission_id}/stream")
async def stream_uav_telemetry_sse(
    mission_id: int, request: Request, db: Session = Depends(get_db)
) -> StreamingResponse:
    if authenticate_ws_token(request, db, ("ADMIN",)) is None:  # type: ignore[arg-type]
        raise HTTPException(status_code=401, detail="Admin token required")
    cfg = get_settings()
    sse_session_factory = sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())

    async def _gen() -> AsyncGenerator[str, None]:
        for _ in range(120):
            with sse_session_factory() as sdb:
                m = sdb.get(UavMission, mission_id)
                if m is None:
                    yield 'event: error\ndata: {"detail": "Mission not found"}\n\n'
                    return
                if m.status in ("ACTIVE", "RETURNING"):
                    m = step_mission(
                        sdb,
                        m,
                        sim_seconds=cfg.UAV_SIM_TICK_SECONDS * cfg.UAV_SIM_TIME_MULTIPLIER,
                    )
                payload = json.dumps(_telemetry_payload(m))
                yield f"data: {payload}\n\n"
                if m.status in ("COMPLETED", "ABORTED", "NO_GO", "GROUNDED"):
                    return
            await asyncio.sleep(cfg.UAV_SIM_TICK_SECONDS)

    return StreamingResponse(_gen(), media_type="text/event-stream")


@ws_router.websocket("/uav/missions/{mission_id}/ws")
async def uav_telemetry_ws(
    websocket: WebSocket, mission_id: int, db: Session = Depends(get_db)
) -> None:
    auth_user = authenticate_ws_token(websocket, db, ("ADMIN",))
    if auth_user is None:
        await websocket.close(code=1008)
        return
    loop_session_factory = sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())
    await websocket.accept()
    cfg = get_settings()
    try:
        while True:
            with loop_session_factory() as loop_db:
                m = loop_db.get(UavMission, mission_id)
                if m is None:
                    await websocket.send_json({"error": "Mission not found"})
                    await websocket.close()
                    return
                if m.status in ("ACTIVE", "RETURNING"):
                    m = step_mission(
                        loop_db,
                        m,
                        sim_seconds=cfg.UAV_SIM_TICK_SECONDS * cfg.UAV_SIM_TIME_MULTIPLIER,
                    )
                await websocket.send_json(_telemetry_payload(m))
                if m.status in ("COMPLETED", "ABORTED", "NO_GO", "GROUNDED"):
                    await asyncio.sleep(0.5)
                    return
            await asyncio.sleep(cfg.UAV_SIM_TICK_SECONDS)
    except WebSocketDisconnect:
        return
