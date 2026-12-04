from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.geo import haversine_km
from app.engines.uav.wind_triangle import compute_wind_triangle_leg
from app.models import DecisionLog, UavDepot, UavMission


def create_mission_from_plan(
    db: Session,
    incident_id: int,
    depot: UavDepot,
    plan,
    mission_code: str,
) -> UavMission:
    status = "PLANNED" if plan.feasible else "NO_GO"
    mission = UavMission(
        mission_code=mission_code,
        incident_id=incident_id,
        depot_id=depot.id,
        depot_code=depot.depot_id,
        status=status,
        feasibility_status=plan.feasibility_status,
        coverage_type=plan.coverage_type,
        reasons=plan.reasons,
        waypoints=plan.waypoints,
        planned_distance_km=plan.planned_distance_km,
        planned_duration_min=plan.planned_duration_min,
        estimated_battery_used_pct=plan.estimated_battery_used_pct,
        planned_coverage_pct=plan.planned_coverage_pct,
        current_lat=depot.latitude,
        current_lon=depot.longitude,
        current_heading_deg=0.0,
        current_ground_speed_kmh=0.0,
        current_battery_pct=100.0,
        current_waypoint_idx=0,
        current_phase="STANDBY" if plan.feasible else "NO_GO",
        achieved_coverage_pct=0.0,
        wind_speed_kmh=plan.wind_speed_kmh,
        downwind_bearing_deg=plan.downwind_bearing_deg,
        headwind_kmh=0.0,
        crosswind_kmh=0.0,
        trail=[[depot.latitude, depot.longitude]],
    )
    db.add(mission)
    db.flush()
    db.add(
        DecisionLog(
            mission_id=mission.id,
            incident_id=incident_id,
            decision="LAUNCH_READY" if plan.feasible else "NO_GO",
            reason="; ".join(plan.reasons),
            details={
                "feasibility_status": plan.feasibility_status,
                "coverage_type": plan.coverage_type,
                "planned_distance_km": plan.planned_distance_km,
            },
        )
    )
    db.commit()
    db.refresh(mission)
    return mission


def start_mission(db: Session, mission: UavMission) -> UavMission:
    if not mission.waypoints or mission.status in ("NO_GO", "GROUNDED"):
        raise ValueError("Cannot start a NO_GO or GROUNDED mission")
    if mission.status == "COMPLETED":
        raise ValueError("Mission already completed")
    mission.status = "ACTIVE"
    mission.current_phase = "OUTBOUND"
    if mission.current_waypoint_idx == 0 and len(mission.waypoints) > 1:
        mission.current_waypoint_idx = 1
    db.add(
        DecisionLog(
            mission_id=mission.id,
            incident_id=mission.incident_id,
            decision="LAUNCH",
            reason=(
                f"Simulated UAV mission {mission.mission_code} launched from {mission.depot_code}."
            ),
            details={"battery_pct": mission.current_battery_pct},
        )
    )
    db.commit()
    db.refresh(mission)
    return mission


def abort_mission(
    db: Session,
    mission: UavMission,
    reason: str = "Operator manual abort / RTB command",
    decision_label: str = "ABORT_AND_RETURN",
) -> UavMission:
    depot = db.get(UavDepot, mission.depot_id)
    if depot is None:
        raise ValueError("Depot not found")
    # Replace remaining waypoints with direct RTB to depot
    visited = mission.waypoints[: max(1, mission.current_waypoint_idx)]
    rtb_wp = {
        "seq": len(visited),
        "lat": round(depot.latitude, 6),
        "lon": round(depot.longitude, 6),
        "phase": "RTB",
        "distance_from_prev_km": round(
            haversine_km(mission.current_lat, mission.current_lon, depot.latitude, depot.longitude),
            3,
        ),
        "leg_ground_speed_kmh": depot.cruise_airspeed_kmh,
        "crab_angle_deg": 0.0,
        "headwind_kmh": 0.0,
        "crosswind_kmh": 0.0,
        "battery_at_arrival_pct": mission.current_battery_pct,
        "rtb_required_pct": depot.mandatory_rtb_reserve_pct,
    }
    mission.waypoints = visited + [rtb_wp]
    mission.current_waypoint_idx = len(visited)
    mission.status = "RETURNING"
    mission.current_phase = "RTB"
    db.add(
        DecisionLog(
            mission_id=mission.id,
            incident_id=mission.incident_id,
            decision=decision_label,
            reason=reason,
            details={
                "lat": mission.current_lat,
                "lon": mission.current_lon,
                "battery_pct": mission.current_battery_pct,
            },
        )
    )
    db.commit()
    db.refresh(mission)
    return mission


def step_mission(
    db: Session,
    mission: UavMission,
    sim_seconds: float,
    wind_speed_kmh: float | None = None,
    downwind_bearing_deg: float | None = None,
) -> UavMission:
    """Advance a simulated UAV mission forward by `sim_seconds`."""
    if mission.status not in ("ACTIVE", "RETURNING"):
        return mission
    if not mission.waypoints or mission.current_waypoint_idx >= len(mission.waypoints):
        mission.status = "COMPLETED"
        mission.current_phase = "LANDED"
        db.commit()
        db.refresh(mission)
        return mission

    depot = db.get(UavDepot, mission.depot_id)
    if depot is None:
        return mission

    w_spd = mission.wind_speed_kmh if wind_speed_kmh is None else wind_speed_kmh
    w_dir = mission.downwind_bearing_deg if downwind_bearing_deg is None else downwind_bearing_deg
    mission.wind_speed_kmh = w_spd
    mission.downwind_bearing_deg = w_dir

    remaining_sec = float(sim_seconds)
    trail = list(mission.trail or [])

    while remaining_sec > 0 and mission.current_waypoint_idx < len(mission.waypoints):
        target = mission.waypoints[mission.current_waypoint_idx]
        leg = compute_wind_triangle_leg(
            mission.current_lat,
            mission.current_lon,
            target["lat"],
            target["lon"],
            depot.cruise_airspeed_kmh,
            w_spd,
            w_dir,
            depot.max_battery_min,
        )
        mission.current_heading_deg = leg.heading_deg
        mission.current_ground_speed_kmh = leg.ground_speed_kmh
        mission.headwind_kmh = leg.headwind_kmh
        mission.crosswind_kmh = leg.crosswind_kmh
        mission.current_phase = target["phase"]
        if target["phase"] == "RTB":
            mission.status = "RETURNING"

        if not leg.feasible or leg.ground_speed_kmh <= 0:
            # Wind exceeds airspeed -> abort/ground
            mission.status = "GROUNDED"
            mission.current_phase = "GROUNDED"
            break

        dist_to_wp = leg.distance_km
        time_to_wp_sec = (dist_to_wp / leg.ground_speed_kmh) * 3600.0

        if remaining_sec >= time_to_wp_sec:
            # Arrive at waypoint
            elapsed_min = time_to_wp_sec / 60.0
            bat_used = (elapsed_min / max(1.0, depot.max_battery_min)) * 100.0
            mission.current_battery_pct = round(max(0.0, mission.current_battery_pct - bat_used), 2)
            mission.current_lat = target["lat"]
            mission.current_lon = target["lon"]
            trail.append([round(target["lat"], 6), round(target["lon"], 6)])
            remaining_sec -= time_to_wp_sec
            mission.current_waypoint_idx += 1

            # Update scan progress
            scan_total = sum(1 for w in mission.waypoints if w["phase"] == "SCANNING")
            scan_done = sum(
                1
                for w in mission.waypoints[: mission.current_waypoint_idx]
                if w["phase"] == "SCANNING"
            )
            if scan_total > 0:
                mission.achieved_coverage_pct = round(
                    mission.planned_coverage_pct * (scan_done / scan_total), 2
                )

            if mission.current_waypoint_idx >= len(mission.waypoints):
                mission.status = "COMPLETED"
                mission.current_phase = "LANDED"
                mission.current_ground_speed_kmh = 0.0
                break
        else:
            # Move fraction along leg
            frac = remaining_sec / max(1e-6, time_to_wp_sec)
            mission.current_lat = round(
                mission.current_lat + (target["lat"] - mission.current_lat) * frac, 6
            )
            mission.current_lon = round(
                mission.current_lon + (target["lon"] - mission.current_lon) * frac, 6
            )
            elapsed_min = remaining_sec / 60.0
            bat_used = (elapsed_min / max(1.0, depot.max_battery_min)) * 100.0
            mission.current_battery_pct = round(max(0.0, mission.current_battery_pct - bat_used), 2)
            trail.append([mission.current_lat, mission.current_lon])
            remaining_sec = 0.0

    mission.trail = trail[-500:]
    db.commit()
    db.refresh(mission)
    return mission
