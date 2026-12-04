from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from shapely import affinity
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.geo import to_local_km, to_wgs84
from app.engines.spread import sample_environment
from app.engines.uav.wind_triangle import compute_wind_triangle_leg
from app.models import Incident, UavDepot


@dataclass
class MissionPlan:
    feasible: bool
    feasibility_status: str  # GO | PARTIAL | NO_GO
    coverage_type: str  # FULL | PARTIAL | NONE
    reasons: list[str]
    waypoints: list[dict]
    planned_distance_km: float
    planned_duration_min: float
    estimated_battery_used_pct: float
    planned_coverage_pct: float
    wind_speed_kmh: float
    downwind_bearing_deg: float


def generate_boustrophedon_waypoints(
    footprint: Polygon,
    ref_lat: float,
    ref_lon: float,
    sensor_swath_m: float,
    overlap_ratio: float,
) -> tuple[list[tuple[float, float]], float]:
    """Generate boustrophedon scan waypoints aligned with the footprint's long axis.

    Returns ([(lat, lon), ...], long_axis_angle_deg).
    """
    local_fp = to_local_km(footprint, ref_lat, ref_lon)
    mrr = local_fp.minimum_rotated_rectangle
    coords = list(mrr.exterior.coords)

    # Determine longest edge orientation of MRR
    best_len = -1.0
    axis_deg = 0.0
    for i in range(min(4, len(coords) - 1)):
        x0, y0 = coords[i]
        x1, y1 = coords[i + 1]
        dx, dy = x1 - x0, y1 - y0
        seg_len = math.hypot(dx, dy)
        if seg_len > best_len:
            best_len = seg_len
            axis_deg = math.degrees(math.atan2(dy, dx))

    rot_fp = affinity.rotate(local_fp, -axis_deg, origin=(0.0, 0.0), use_radians=False)
    min_x, min_y, max_x, max_y = rot_fp.bounds
    lane_spacing_km = max(0.05, (sensor_swath_m / 1000.0) * (1.0 - overlap_ratio))

    height = max_y - min_y
    if height <= lane_spacing_km:
        ys = [0.5 * (min_y + max_y)]
    else:
        ys = []
        y = min_y + 0.5 * lane_spacing_km
        while y <= max_y - 0.15 * lane_spacing_km:
            ys.append(y)
            y += lane_spacing_km
        if not ys:
            ys = [0.5 * (min_y + max_y)]

    rot_waypoints: list[tuple[float, float]] = []
    for idx, y in enumerate(ys):
        scan_line = LineString([(min_x - 0.5, y), (max_x + 0.5, y)])
        inter = rot_fp.intersection(scan_line)
        if inter.is_empty:
            continue
        if inter.geom_type == "LineString":
            xs = [inter.coords[0][0], inter.coords[-1][0]]
        elif inter.geom_type == "MultiLineString":
            all_x = [c[0] for seg in inter.geoms for c in seg.coords]
            xs = [min(all_x), max(all_x)]
        else:
            continue

        x_start, x_end = (min(xs), max(xs)) if idx % 2 == 0 else (max(xs), min(xs))
        rot_waypoints.append((x_start, y))
        rot_waypoints.append((x_end, y))

    if not rot_waypoints:
        c = local_fp.centroid
        rot_waypoints = [(float(c.x), float(c.y))]

    wgs_pts: list[tuple[float, float]] = []
    for rx, ry in rot_waypoints:
        unrot = affinity.rotate(Point(rx, ry), axis_deg, origin=(0.0, 0.0), use_radians=False)
        wgs = to_wgs84(unrot, ref_lat, ref_lon)
        wgs_pts.append((float(wgs.y), float(wgs.x)))
    return wgs_pts, axis_deg


def _estimate_coverage_pct(
    footprint: Polygon,
    ref_lat: float,
    ref_lon: float,
    scan_pts: list[tuple[float, float]],
    sensor_swath_m: float,
) -> float:
    if len(scan_pts) < 2:
        return 0.0
    local_fp = to_local_km(footprint, ref_lat, ref_lon)
    if local_fp.area <= 0:
        return 0.0
    local_line_pts = [to_local_km(Point(lon, lat), ref_lat, ref_lon) for lat, lon in scan_pts]
    swath_half_km = (sensor_swath_m / 1000.0) / 2.0
    segments = [
        LineString([local_line_pts[i], local_line_pts[i + 1]]).buffer(swath_half_km, quad_segs=4)
        for i in range(0, len(local_line_pts) - 1, 2)
    ]
    if not segments:
        segments = [LineString(local_line_pts).buffer(swath_half_km, quad_segs=4)]
    covered = unary_union(segments).intersection(local_fp)
    return round(min(100.0, (covered.area / local_fp.area) * 100.0), 2)


def _evaluate_route(
    start_lat: float,
    start_lon: float,
    start_battery_pct: float,
    scan_wps: list[tuple[float, float]],
    depot: UavDepot,
    wind_speed_kmh: float,
    downwind_bearing_deg: float,
    start_phase: str = "OUTBOUND",
) -> tuple[bool, list[dict], float, float, float, str | None]:
    """Simulate route leg-by-leg and enforce RTB reserve at every waypoint."""
    waypoints: list[dict] = [
        {
            "seq": 0,
            "lat": round(start_lat, 6),
            "lon": round(start_lon, 6),
            "phase": start_phase,
            "distance_from_prev_km": 0.0,
            "leg_ground_speed_kmh": 0.0,
            "crab_angle_deg": 0.0,
            "headwind_kmh": 0.0,
            "crosswind_kmh": 0.0,
            "battery_at_arrival_pct": round(start_battery_pct, 2),
            "rtb_required_pct": 0.0,
        }
    ]
    cur_lat, cur_lon, cur_bat = start_lat, start_lon, start_battery_pct
    total_dist = 0.0
    total_dur = 0.0

    for idx, (wlat, wlon) in enumerate(scan_wps):
        leg = compute_wind_triangle_leg(
            cur_lat,
            cur_lon,
            wlat,
            wlon,
            depot.cruise_airspeed_kmh,
            wind_speed_kmh,
            downwind_bearing_deg,
            depot.max_battery_min,
        )
        if not leg.feasible:
            return False, [], 0.0, 0.0, 0.0, leg.reason

        bat_after = cur_bat - leg.battery_pct
        rtb_leg = compute_wind_triangle_leg(
            wlat,
            wlon,
            depot.latitude,
            depot.longitude,
            depot.cruise_airspeed_kmh,
            wind_speed_kmh,
            downwind_bearing_deg,
            depot.max_battery_min,
        )
        if not rtb_leg.feasible:
            return False, [], 0.0, 0.0, 0.0, f"RTB infeasible: {rtb_leg.reason}"

        rtb_required = depot.mandatory_rtb_reserve_pct + rtb_leg.battery_pct
        if bat_after < rtb_required:
            return (
                False,
                [],
                0.0,
                0.0,
                0.0,
                (
                    f"RTB reserve violated at scan waypoint {idx + 1}: "
                    f"battery {bat_after:.1f}% < required {rtb_required:.1f}% "
                    f"(return {rtb_leg.battery_pct:.1f}% + "
                    f"reserve {depot.mandatory_rtb_reserve_pct:.0f}%)"
                ),
            )

        total_dist += leg.distance_km
        total_dur += leg.duration_min
        cur_lat, cur_lon, cur_bat = wlat, wlon, bat_after
        waypoints.append(
            {
                "seq": len(waypoints),
                "lat": round(wlat, 6),
                "lon": round(wlon, 6),
                "phase": "SCANNING",
                "distance_from_prev_km": leg.distance_km,
                "leg_ground_speed_kmh": leg.ground_speed_kmh,
                "crab_angle_deg": leg.crab_angle_deg,
                "headwind_kmh": leg.headwind_kmh,
                "crosswind_kmh": leg.crosswind_kmh,
                "battery_at_arrival_pct": round(cur_bat, 2),
                "rtb_required_pct": round(rtb_required, 2),
            }
        )

    # Final return leg to depot
    rtb = compute_wind_triangle_leg(
        cur_lat,
        cur_lon,
        depot.latitude,
        depot.longitude,
        depot.cruise_airspeed_kmh,
        wind_speed_kmh,
        downwind_bearing_deg,
        depot.max_battery_min,
    )
    if not rtb.feasible:
        return False, [], 0.0, 0.0, 0.0, f"RTB infeasible: {rtb.reason}"

    bat_home = cur_bat - rtb.battery_pct
    if bat_home < depot.mandatory_rtb_reserve_pct:
        return (
            False,
            [],
            0.0,
            0.0,
            0.0,
            (
                f"Landing battery {bat_home:.1f}% below mandatory RTB reserve "
                f"{depot.mandatory_rtb_reserve_pct:.0f}%"
            ),
        )

    total_dist += rtb.distance_km
    total_dur += rtb.duration_min
    waypoints.append(
        {
            "seq": len(waypoints),
            "lat": round(depot.latitude, 6),
            "lon": round(depot.longitude, 6),
            "phase": "RTB",
            "distance_from_prev_km": rtb.distance_km,
            "leg_ground_speed_kmh": rtb.ground_speed_kmh,
            "crab_angle_deg": rtb.crab_angle_deg,
            "headwind_kmh": rtb.headwind_kmh,
            "crosswind_kmh": rtb.crosswind_kmh,
            "battery_at_arrival_pct": round(bat_home, 2),
            "rtb_required_pct": round(depot.mandatory_rtb_reserve_pct, 2),
        }
    )
    used_pct = round(start_battery_pct - bat_home, 2)
    return True, waypoints, round(total_dist, 3), round(total_dur, 2), used_pct, None


def plan_uav_mission(
    db: Session,
    incident: Incident,
    depot: UavDepot,
    at_time: datetime | None = None,
    start_lat: float | None = None,
    start_lon: float | None = None,
    start_battery_pct: float = 100.0,
    scan_waypoints_override: list[tuple[float, float]] | None = None,
    settings: Settings | None = None,
) -> MissionPlan:
    """Assess UAV feasibility and generate a wind-corrected boustrophedon route."""
    cfg = settings or get_settings()
    ref_time = at_time or incident.last_seen
    env = sample_environment(db, incident.centroid_lat, incident.centroid_lon, ref_time, cfg)

    origin_lat = depot.latitude if start_lat is None else start_lat
    origin_lon = depot.longitude if start_lon is None else start_lon

    if env.wind_speed_kmh > depot.max_safe_wind_kmh:
        return MissionPlan(
            feasible=False,
            feasibility_status="NO_GO",
            coverage_type="NONE",
            reasons=[
                f"Wind {env.wind_speed_kmh:.1f} km/h exceeds max safe wind "
                f"{depot.max_safe_wind_kmh:.1f} km/h for {depot.uav_model}."
            ],
            waypoints=[],
            planned_distance_km=0.0,
            planned_duration_min=0.0,
            estimated_battery_used_pct=0.0,
            planned_coverage_pct=0.0,
            wind_speed_kmh=env.wind_speed_kmh,
            downwind_bearing_deg=env.downwind_bearing_deg,
        )

    if scan_waypoints_override is not None:
        scan_wps = list(scan_waypoints_override)
    else:
        scan_wps, _ = generate_boustrophedon_waypoints(
            incident.footprint_geom,
            incident.centroid_lat,
            incident.centroid_lon,
            depot.sensor_swath_m,
            cfg.UAV_SWATH_OVERLAP_RATIO,
        )

    ok, wps, dist, dur, used, fail_reason = _evaluate_route(
        origin_lat,
        origin_lon,
        start_battery_pct,
        scan_wps,
        depot,
        env.wind_speed_kmh,
        env.downwind_bearing_deg,
        start_phase="OUTBOUND" if start_lat is None else "REROUTE",
    )
    if ok:
        cov = _estimate_coverage_pct(
            incident.footprint_geom,
            incident.centroid_lat,
            incident.centroid_lon,
            scan_wps,
            depot.sensor_swath_m,
        )
        return MissionPlan(
            feasible=True,
            feasibility_status="GO",
            coverage_type="FULL",
            reasons=[
                f"All {len(scan_wps)} scan waypoints and wind-corrected RTB satisfy "
                f"{depot.mandatory_rtb_reserve_pct:.0f}% reserve "
                f"(wind {env.wind_speed_kmh:.1f} km/h)."
            ],
            waypoints=wps,
            planned_distance_km=dist,
            planned_duration_min=dur,
            estimated_battery_used_pct=used,
            planned_coverage_pct=cov,
            wind_speed_kmh=env.wind_speed_kmh,
            downwind_bearing_deg=env.downwind_bearing_deg,
        )

    # Try partial coverage fallback (at least 2 waypoints = 1 scan pass)
    for k in range(len(scan_wps) - 1, 1, -1):
        sub_wps = scan_wps[:k]
        ok_p, wps_p, dist_p, dur_p, used_p, _ = _evaluate_route(
            origin_lat,
            origin_lon,
            start_battery_pct,
            sub_wps,
            depot,
            env.wind_speed_kmh,
            env.downwind_bearing_deg,
            start_phase="OUTBOUND" if start_lat is None else "REROUTE",
        )
        if ok_p:
            cov_p = _estimate_coverage_pct(
                incident.footprint_geom,
                incident.centroid_lat,
                incident.centroid_lon,
                sub_wps,
                depot.sensor_swath_m,
            )
            return MissionPlan(
                feasible=True,
                feasibility_status="PARTIAL",
                coverage_type="PARTIAL",
                reasons=[
                    f"Full coverage infeasible ({fail_reason}). "
                    f"Proposing partial coverage ({k}/{len(scan_wps)} waypoints, {cov_p:.1f}%)."
                ],
                waypoints=wps_p,
                planned_distance_km=dist_p,
                planned_duration_min=dur_p,
                estimated_battery_used_pct=used_p,
                planned_coverage_pct=cov_p,
                wind_speed_kmh=env.wind_speed_kmh,
                downwind_bearing_deg=env.downwind_bearing_deg,
            )

    return MissionPlan(
        feasible=False,
        feasibility_status="NO_GO",
        coverage_type="NONE",
        reasons=[
            f"Mission NO-GO from {depot.depot_id} to {incident.incident_code}: "
            f"{fail_reason or 'range or wind constraint violated'}."
        ],
        waypoints=[],
        planned_distance_km=0.0,
        planned_duration_min=0.0,
        estimated_battery_used_pct=0.0,
        planned_coverage_pct=0.0,
        wind_speed_kmh=env.wind_speed_kmh,
        downwind_bearing_deg=env.downwind_bearing_deg,
    )
