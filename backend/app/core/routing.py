"""Real-world OpenStreetMap road routing (OSRM) for ground emergency response teams."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx

from app.core.geo import haversine_km

if TYPE_CHECKING:
    from app.models.fire import Incident
    from app.models.teams import EmergencyTeam

_OSRM_BASE_URL = "https://router.project-osrm.org/route/v1/driving"
_ROUTE_CACHE: dict[tuple[float, float, float, float], RoadRoute] = {}


@dataclass(frozen=True)
class RoadRoute:
    coordinates: list[list[float]]  # [[lat, lon], ...]
    distance_km: float
    duration_min: float
    steps: list[dict]
    source: str  # "osrm" | "fallback_direct"


def _format_step_instruction(step: dict) -> str:
    maneuver = step.get("maneuver") or {}
    m_type = str(maneuver.get("type") or "continue").replace("_", " ").strip()
    modifier = str(maneuver.get("modifier") or "").replace("_", " ").strip()
    name = str(step.get("name") or "").strip()
    ref = str(step.get("ref") or "").strip()
    road = name or ref

    if m_type == "depart":
        action = "Depart"
    elif m_type == "arrive":
        action = "Arrive near incident zone"
    elif m_type == "roundabout" or m_type == "rotary":
        exit_no = maneuver.get("exit")
        action = f"Take roundabout exit {exit_no}" if exit_no else "Enter roundabout"
    elif modifier and m_type in {"turn", "end of road", "fork", "merge", "off ramp", "on ramp"}:
        action = f"{m_type.title()} {modifier}"
    elif modifier:
        action = f"Keep {modifier}"
    else:
        action = m_type.title()

    return f"{action} on {road}" if road and m_type != "arrive" else action


def _osrm_disabled_for_tests() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) and os.environ.get("OEW_ENABLE_OSRM_IN_TESTS") != "1"


def compute_road_route(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
) -> RoadRoute:
    """Resolve a turn-by-turn driving road route via OSRM, with offline fallback."""
    cache_key = (
        round(start_lat, 4),
        round(start_lon, 4),
        round(end_lat, 4),
        round(end_lon, 4),
    )
    cached = _ROUTE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    if not _osrm_disabled_for_tests():
        url = f"{_OSRM_BASE_URL}/{start_lon:.6f},{start_lat:.6f};{end_lon:.6f},{end_lat:.6f}"
        try:
            resp = httpx.get(
                url,
                params={
                    "overview": "full",
                    "geometries": "geojson",
                    "steps": "true",
                    "alternatives": "true",
                    "continue_straight": "false",
                },
                timeout=4.5,
            )
            if resp.status_code == 200:
                payload = resp.json()
                routes = payload.get("routes") or []
                if payload.get("code") == "Ok" and routes:
                    parsed_candidates: list[tuple[float, dict, list[list[float]]]] = []
                    for candidate in routes:
                        raw_coords = (candidate.get("geometry") or {}).get("coordinates") or []
                        lat_lon_coords = [
                            [round(float(pt[1]), 6), round(float(pt[0]), 6)]
                            for pt in raw_coords
                            if isinstance(pt, (list, tuple)) and len(pt) >= 2
                        ]
                        if len(lat_lon_coords) >= 2:
                            parsed_candidates.append(
                                (float(candidate.get("distance", float("inf"))), candidate, lat_lon_coords)
                            )
                    if parsed_candidates:
                        # Prefer the shortest passable road path rather than long highway detours.
                        _, route, lat_lon_coords = min(parsed_candidates, key=lambda item: item[0])
                        dist_km = round(max(0.1, float(route.get("distance", 0.0)) / 1000.0), 2)
                        dur_min = round(max(3.0, float(route.get("duration", 0.0)) / 60.0), 1)
                        steps_out: list[dict] = []
                        for leg in route.get("legs") or []:
                            for step in leg.get("steps") or []:
                                s_dist = round(float(step.get("distance", 0.0)), 1)
                                s_dur = round(float(step.get("duration", 0.0)), 1)
                                loc = (step.get("maneuver") or {}).get("location")
                                steps_out.append(
                                    {
                                        "instruction": _format_step_instruction(step),
                                        "road": str(step.get("name") or step.get("ref") or ""),
                                        "distance_m": s_dist,
                                        "duration_s": s_dur,
                                        "lat": round(float(loc[1]), 6) if loc and len(loc) >= 2 else None,
                                        "lon": round(float(loc[0]), 6) if loc and len(loc) >= 2 else None,
                                    }
                                )
                        result = RoadRoute(
                            coordinates=lat_lon_coords,
                            distance_km=dist_km,
                            duration_min=dur_min,
                            steps=steps_out,
                            source="osrm",
                        )
                        if len(_ROUTE_CACHE) > 256:
                            _ROUTE_CACHE.clear()
                        _ROUTE_CACHE[cache_key] = result
                        return result
        except Exception:
            pass

    direct_km = round(max(0.1, haversine_km(start_lat, start_lon, end_lat, end_lon)), 2)
    direct_eta = round(max(4.0, (direct_km / 65.0) * 60.0), 1)
    return RoadRoute(
        coordinates=[
            [round(float(start_lat), 6), round(float(start_lon), 6)],
            [round(float(end_lat), 6), round(float(end_lon), 6)],
        ],
        distance_km=direct_km,
        duration_min=direct_eta,
        steps=[
            {
                "instruction": "Proceed directly (road router unavailable)",
                "road": "",
                "distance_m": round(direct_km * 1000.0, 1),
                "duration_s": round(direct_eta * 60.0, 1),
                "lat": round(float(start_lat), 6),
                "lon": round(float(start_lon), 6),
            }
        ],
        source="fallback_direct",
    )


def apply_road_route_to_team(
    team: EmergencyTeam,
    incident: Incident,
    *,
    start_lat: float | None = None,
    start_lon: float | None = None,
) -> RoadRoute:
    """Compute road route from team's origin/current position to incident and store on team."""
    origin_lat = team.current_lat if start_lat is None else start_lat
    origin_lon = team.current_lon if start_lon is None else start_lon
    route = compute_road_route(origin_lat, origin_lon, incident.centroid_lat, incident.centroid_lon)
    team.eta_min = route.duration_min
    team.route_coords = route.coordinates
    team.route_distance_km = route.distance_km
    team.route_steps = route.steps
    team.route_source = route.source
    return route


def clear_team_route(team: EmergencyTeam) -> None:
    """Clear stored road route when a team stands down / completes deployment."""
    team.route_coords = None
    team.route_distance_km = None
    team.route_steps = None
    team.route_source = None
