"""Real-time SSE event stream, live weather wind overlay, Nominatim geocode & situation report."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from shapely.geometry import mapping
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.realtime import event_broker, response_cache
from app.core.security import (
    authenticate_ws_token,
    get_current_user,
    get_user_membership,
    require_roles,
)
from app.db.session import get_db
from app.engines.spread import compute_incident_spread_and_threats
from app.models import (
    AlertLog,
    FieldReport,
    Incident,
    IncidentSnapshot,
    Intervention,
    PublicWarning,
    UavMission,
    User,
)

router = APIRouter(tags=["phase11-realtime"])
_require_admin = require_roles("ADMIN")
_require_ops = require_roles("ADMIN", "EMERGENCY_TEAM")


@router.get("/events/stream")
async def stream_realtime_events(
    request: Request,
    token: str | None = Query(default=None, description="JWT access token"),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Role-scoped Server-Sent Events stream for instant alerts without polling."""
    _ = token
    user = authenticate_ws_token(
        request,  # type: ignore[arg-type]
        db,
        ("ADMIN", "EMERGENCY_TEAM", "CITIZEN"),
    )
    if user is None:
        raise HTTPException(status_code=401, detail="Unauthorized stream token")
    mem = get_user_membership(db, user.id)
    team_id = mem.team_id if mem else None
    loop = asyncio.get_running_loop()
    sub = event_broker.subscribe(
        role=user.role,
        user_id=user.id,
        team_id=team_id,
        loop=loop,
    )

    async def _generator():
        try:
            yield f"event: ready\ndata: {{\"role\": \"{user.role}\"}}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(sub.queue.get(), timeout=20.0)
                    yield f"data: {msg}\n\n"
                except TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            event_broker.unsubscribe(sub)

    return StreamingResponse(
        _generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/public/geocode")
def geocode_place(
    q: str = Query(..., min_length=2, max_length=120),
    _user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Resolve town/forest name via OpenStreetMap Nominatim for Search Area cookies."""
    norm = q.strip().lower()
    cache_key = f"geocode:{norm}"
    cached = response_cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        with httpx.Client(timeout=6.0) as client:
            resp = client.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": q.strip(), "format": "json", "limit": 5, "addressdetails": 1},
                headers={"User-Agent": "OEW-Wildfire-Command/1.0"},
            )
            resp.raise_for_status()
            raw = resp.json()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Live geocoding service unreachable; use preset or coordinates.",
        ) from exc

    results = [
        {
            "display_name": str(item.get("display_name", q)),
            "lat": float(item["lat"]),
            "lon": float(item["lon"]),
        }
        for item in raw
        if "lat" in item and "lon" in item
    ]
    response_cache.set(cache_key, results, ttl_seconds=900.0)
    return results


@router.get("/weather/live", dependencies=[Depends(_require_ops)])
def get_live_wind(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
) -> dict[str, Any]:
    """Fetch live 10m wind speed & direction from Open-Meteo for operational context."""
    cache_key = f"wind:{round(lat, 2)}:{round(lon, 2)}"
    cached = response_cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        with httpx.Client(timeout=6.0) as client:
            resp = client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "wind_speed_10m,wind_direction_10m,temperature_2m,relative_humidity_2m,precipitation",
                    "wind_speed_unit": "kmh",
                },
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Live Open-Meteo weather service unreachable.",
        ) from exc

    cur = data.get("current", {})
    from_deg = float(cur.get("wind_direction_10m", 0.0))
    downwind_deg = (from_deg + 180.0) % 360.0
    out = {
        "source": "Open-Meteo (Live)",
        "latitude": lat,
        "longitude": lon,
        "wind_speed_kmh": float(cur.get("wind_speed_10m", 0.0)),
        "wind_from_deg": from_deg,
        "downwind_bearing_deg": downwind_deg,
        "temperature_c": cur.get("temperature_2m"),
        "relative_humidity_pct": cur.get("relative_humidity_2m"),
        "precipitation_mm": cur.get("precipitation"),
        "observed_at": cur.get("time") or datetime.now(UTC).isoformat(),
    }
    response_cache.set(cache_key, out, ttl_seconds=600.0)
    return out


@router.get(
    "/admin/incidents/{incident_id}/situation-report",
    dependencies=[Depends(_require_admin)],
)
def export_incident_situation_report(
    incident_id: int,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Export structured situation report for an active or historical wildfire incident."""
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    snaps = (
        db.execute(
            select(IncidentSnapshot)
            .where(IncidentSnapshot.incident_id == inc.id)
            .order_by(IncidentSnapshot.window_end.asc())
        )
        .scalars()
        .all()
    )
    _, projections, threats = compute_incident_spread_and_threats(db, inc)
    interventions = (
        db.execute(
            select(Intervention)
            .where(Intervention.incident_id == inc.id)
            .order_by(Intervention.id.asc())
        )
        .scalars()
        .all()
    )
    field_reps = (
        db.execute(select(FieldReport).where(FieldReport.incident_id == inc.id))
        .scalars()
        .all()
    )
    uavs = (
        db.execute(select(UavMission).where(UavMission.incident_id == inc.id))
        .scalars()
        .all()
    )
    warnings = (
        db.execute(select(PublicWarning).where(PublicWarning.incident_id == inc.id))
        .scalars()
        .all()
    )
    alerts = (
        db.execute(
            select(AlertLog)
            .where(AlertLog.incident_id == inc.id, AlertLog.status == "SENT")
            .order_by(AlertLog.id.desc())
        )
        .scalars()
        .all()
    )

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "incident": {
            "id": inc.id,
            "incident_code": inc.incident_code,
            "name": inc.name,
            "severity": inc.severity,
            "status": inc.status,
            "lifecycle_state": inc.lifecycle_state,
            "boundary_status": inc.boundary_status,
            "area_km2": inc.area_km2,
            "centroid_lat": inc.centroid_lat,
            "centroid_lon": inc.centroid_lon,
            "detection_count": inc.detection_count,
            "total_frp_mw": inc.total_frp_mw,
            "max_frp_mw": inc.max_frp_mw,
            "evidence_breakdown": inc.evidence_breakdown,
            "first_seen": inc.first_seen.isoformat(),
            "last_seen": inc.last_seen.isoformat(),
        },
        "snapshots": [
            {
                "window_end": s.window_end.isoformat(),
                "area_km2": s.area_km2,
                "detection_count": s.detection_count,
                "total_frp_mw": s.total_frp_mw,
                "trend": s.trend,
            }
            for s in snaps
        ],
        "spread_projections_estimated": [
            {
                "horizon_hours": p.horizon_hours,
                "wind_speed_kmh": p.wind_speed_kmh,
                "downwind_bearing_deg": p.downwind_bearing_deg,
                "spread_rate_kmh": p.spread_rate_kmh,
                "area_km2": p.area_km2,
                "geometry": mapping(p.geom),
            }
            for p in projections
        ],
        "threatened_zones": [
            {
                "zone_id": t.zone_id,
                "zone_name": t.zone_name,
                "priority": t.priority,
                "eti_hours": t.eti_hours,
                "distance_km": t.distance_km,
            }
            for t in threats
            if t.eti_hours is not None or t.intersects_now or t.intersects_6h
        ],
        "interventions": [
            {
                "id": iv.id,
                "team_id": iv.team_id,
                "status": iv.status,
                "notes": iv.notes,
                "created_at": iv.created_at.isoformat(),
            }
            for iv in interventions
        ],
        "field_reports": [
            {
                "category": fr.category,
                "description": fr.description,
                "review_status": fr.review_status,
                "created_at": fr.created_at.isoformat(),
            }
            for fr in field_reps
        ],
        "uav_missions_simulated": [
            {
                "mission_code": m.mission_code,
                "status": m.status,
                "feasibility_status": m.feasibility_status,
                "achieved_coverage_pct": m.achieved_coverage_pct,
                "current_battery_pct": m.current_battery_pct,
                "simulated": True,
            }
            for m in uavs
        ],
        "public_warnings": [
            {
                "id": w.id,
                "title": w.title,
                "severity": w.severity,
                "status": w.status,
                "published_at": w.published_at.isoformat() if w.published_at else None,
            }
            for w in warnings
        ],
        "alerts_sent": [
            {
                "id": a.id,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "message": a.message,
                "created_at": a.created_at.isoformat(),
            }
            for a in alerts[:25]
        ],
    }
