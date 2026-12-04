from __future__ import annotations

import math
from dataclasses import dataclass

from app.core.geo import haversine_km, initial_bearing_deg


@dataclass(frozen=True)
class WindTriangleLeg:
    distance_km: float
    course_bearing_deg: float
    heading_deg: float
    crab_angle_deg: float
    headwind_kmh: float  # positive = headwind (opposing motion), negative = tailwind
    crosswind_kmh: float
    ground_speed_kmh: float
    duration_min: float
    battery_pct: float
    feasible: bool
    reason: str | None = None


def compute_wind_triangle_leg(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    airspeed_kmh: float,
    wind_speed_kmh: float,
    downwind_bearing_deg: float,
    max_battery_min: float,
) -> WindTriangleLeg:
    """Solve the 2D wind triangle for a leg from (lat1, lon1) to (lat2, lon2).

    `downwind_bearing_deg` is the direction the wind is blowing TOWARD (clockwise from North).
    """
    dist_km = haversine_km(lat1, lon1, lat2, lon2)
    if dist_km < 1e-6:
        return WindTriangleLeg(
            distance_km=0.0,
            course_bearing_deg=0.0,
            heading_deg=0.0,
            crab_angle_deg=0.0,
            headwind_kmh=0.0,
            crosswind_kmh=0.0,
            ground_speed_kmh=airspeed_kmh,
            duration_min=0.0,
            battery_pct=0.0,
            feasible=True,
        )

    course_deg = initial_bearing_deg(lat1, lon1, lat2, lon2)
    track_rad = math.radians(course_deg)
    wind_to_rad = math.radians(downwind_bearing_deg)

    # Unit track vector T and right-hand normal P in (East, North)
    tx, ty = math.sin(track_rad), math.cos(track_rad)
    px, py = math.cos(track_rad), -math.sin(track_rad)

    # Wind vector W blowing toward downwind_bearing_deg
    wx = wind_speed_kmh * math.sin(wind_to_rad)
    wy = wind_speed_kmh * math.cos(wind_to_rad)

    w_along = wx * tx + wy * ty  # positive = tailwind
    w_cross = wx * px + wy * py  # positive = wind blowing to the right of track
    headwind = -w_along

    if airspeed_kmh <= 0:
        return WindTriangleLeg(
            distance_km=dist_km,
            course_bearing_deg=course_deg,
            heading_deg=course_deg,
            crab_angle_deg=0.0,
            headwind_kmh=headwind,
            crosswind_kmh=w_cross,
            ground_speed_kmh=0.0,
            duration_min=float("inf"),
            battery_pct=float("inf"),
            feasible=False,
            reason="Invalid airspeed <= 0",
        )

    sin_crab = -w_cross / airspeed_kmh
    if abs(sin_crab) >= 1.0:
        return WindTriangleLeg(
            distance_km=dist_km,
            course_bearing_deg=course_deg,
            heading_deg=course_deg,
            crab_angle_deg=0.0,
            headwind_kmh=headwind,
            crosswind_kmh=w_cross,
            ground_speed_kmh=0.0,
            duration_min=float("inf"),
            battery_pct=float("inf"),
            feasible=False,
            reason=f"Crosswind {abs(w_cross):.1f} km/h exceeds airspeed {airspeed_kmh:.1f} km/h",
        )

    crab_rad = math.asin(sin_crab)
    crab_deg = math.degrees(crab_rad)
    ground_speed = airspeed_kmh * math.cos(crab_rad) + w_along

    if ground_speed <= 1.0:
        return WindTriangleLeg(
            distance_km=dist_km,
            course_bearing_deg=course_deg,
            heading_deg=(course_deg + crab_deg) % 360.0,
            crab_angle_deg=crab_deg,
            headwind_kmh=headwind,
            crosswind_kmh=w_cross,
            ground_speed_kmh=max(0.0, ground_speed),
            duration_min=float("inf"),
            battery_pct=float("inf"),
            feasible=False,
            reason=f"Headwind {headwind:.1f} km/h prevents forward progress",
        )

    duration_min = (dist_km / ground_speed) * 60.0
    battery_pct = (duration_min / max(1.0, max_battery_min)) * 100.0
    heading_deg = (course_deg + crab_deg) % 360.0

    return WindTriangleLeg(
        distance_km=round(dist_km, 4),
        course_bearing_deg=round(course_deg, 2),
        heading_deg=round(heading_deg, 2),
        crab_angle_deg=round(crab_deg, 2),
        headwind_kmh=round(headwind, 2),
        crosswind_kmh=round(w_cross, 2),
        ground_speed_kmh=round(ground_speed, 2),
        duration_min=round(duration_min, 3),
        battery_pct=round(battery_pct, 3),
        feasible=True,
    )
