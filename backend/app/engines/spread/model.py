from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime

from shapely import affinity
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.geo import geom_area_km2, haversine_km, to_local_km, to_wgs84
from app.models import Geofence, Incident, SpreadProjection, ThreatAssessment, WindTerrainGrid


@dataclass(frozen=True)
class EnvSample:
    grid_id: str | None
    grid_distance_km: float
    timestamp: datetime
    wind_speed_kmh: float
    wind_bearing_deg: float
    downwind_bearing_deg: float
    terrain_slope_deg: float
    fuel_dryness_index: float


def resolve_downwind_bearing(wind_bearing_deg: float, convention: str) -> float:
    """Convert configured wind bearing into downwind spread bearing (clockwise from North)."""
    if convention == "from":
        return (wind_bearing_deg + 180.0) % 360.0
    if convention == "to":
        return wind_bearing_deg % 360.0
    raise ValueError(f"Unsupported WIND_BEARING_CONVENTION: {convention}")


def _circular_interp_deg(a_deg: float, b_deg: float, weight: float) -> float:
    a_rad = math.radians(a_deg)
    b_rad = math.radians(b_deg)
    x = (1.0 - weight) * math.cos(a_rad) + weight * math.cos(b_rad)
    y = (1.0 - weight) * math.sin(a_rad) + weight * math.sin(b_rad)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def sample_environment(
    db: Session,
    lat: float,
    lon: float,
    at_time: datetime,
    settings: Settings | None = None,
) -> EnvSample:
    """Find nearest wind/terrain grid point and interpolate linearly to `at_time`."""
    cfg = settings or get_settings()
    if at_time.tzinfo is None:
        at_time = at_time.replace(tzinfo=UTC)

    # Fetch distinct grid locations (overrides take precedence if present)
    all_rows = db.execute(select(WindTerrainGrid)).scalars().all()
    if not all_rows:
        # Safe neutral fallback if wind grid hasn't been loaded
        return EnvSample(
            grid_id=None,
            grid_distance_km=0.0,
            timestamp=at_time,
            wind_speed_kmh=10.0,
            wind_bearing_deg=236.0,
            downwind_bearing_deg=resolve_downwind_bearing(236.0, cfg.WIND_BEARING_CONVENTION),
            terrain_slope_deg=5.0,
            fuel_dryness_index=0.6,
        )

    # Pick nearest grid_id by haversine distance
    by_grid: dict[str, list[WindTerrainGrid]] = {}
    grid_coords: dict[str, tuple[float, float]] = {}
    for row in all_rows:
        by_grid.setdefault(row.grid_id, []).append(row)
        grid_coords[row.grid_id] = (row.latitude, row.longitude)

    nearest_id = min(
        grid_coords,
        key=lambda gid: haversine_km(lat, lon, grid_coords[gid][0], grid_coords[gid][1]),
    )
    nearest_dist = haversine_km(lat, lon, *grid_coords[nearest_id])

    series = sorted(
        by_grid[nearest_id],
        key=lambda r: (
            r.timestamp.replace(tzinfo=UTC) if r.timestamp.tzinfo is None else r.timestamp,
            1 if r.is_override else 0,
        ),
    )

    # Deduplicate same timestamp preferring is_override=True
    deduped: list[WindTerrainGrid] = []
    for item in series:
        ts = item.timestamp.replace(tzinfo=UTC) if item.timestamp.tzinfo is None else item.timestamp
        if deduped and (
            (
                deduped[-1].timestamp.replace(tzinfo=UTC)
                if deduped[-1].timestamp.tzinfo is None
                else deduped[-1].timestamp
            )
            == ts
        ):
            deduped[-1] = item
        else:
            deduped.append(item)

    def _ts(r: WindTerrainGrid) -> datetime:
        return r.timestamp.replace(tzinfo=UTC) if r.timestamp.tzinfo is None else r.timestamp

    before = [r for r in deduped if _ts(r) <= at_time]
    after = [r for r in deduped if _ts(r) >= at_time]

    if before and after:
        r0 = before[-1]
        r1 = after[0]
        t0 = _ts(r0).timestamp()
        t1 = _ts(r1).timestamp()
        if t1 == t0:
            w = 0.0
        else:
            w = max(0.0, min(1.0, (at_time.timestamp() - t0) / (t1 - t0)))
        wind_speed = (1.0 - w) * r0.wind_speed_kmh + w * r1.wind_speed_kmh
        wind_bearing = _circular_interp_deg(r0.wind_bearing_deg, r1.wind_bearing_deg, w)
        slope = (1.0 - w) * r0.terrain_slope_deg + w * r1.terrain_slope_deg
        dryness = (1.0 - w) * r0.fuel_dryness_index + w * r1.fuel_dryness_index
    else:
        chosen = before[-1] if before else after[0]
        wind_speed = chosen.wind_speed_kmh
        wind_bearing = chosen.wind_bearing_deg
        slope = chosen.terrain_slope_deg
        dryness = chosen.fuel_dryness_index

    return EnvSample(
        grid_id=nearest_id,
        grid_distance_km=round(nearest_dist, 3),
        timestamp=at_time,
        wind_speed_kmh=round(wind_speed, 3),
        wind_bearing_deg=round(wind_bearing, 2),
        downwind_bearing_deg=round(
            resolve_downwind_bearing(wind_bearing, cfg.WIND_BEARING_CONVENTION), 2
        ),
        terrain_slope_deg=round(slope, 3),
        fuel_dryness_index=round(dryness, 4),
    )


def compute_head_rate_kmh(
    wind_kmh: float, slope_deg: float, fuel_dryness_index: float, cfg: Settings
) -> float:
    """Simplified operational head spread rate (km/h)."""
    return (
        cfg.SPREAD_R0_KMH
        * (1.0 + cfg.SPREAD_WIND_COEFF * wind_kmh)
        * (1.0 + cfg.SPREAD_SLOPE_COEFF * slope_deg)
        * (cfg.SPREAD_FUEL_BASE + fuel_dryness_index)
    )


def compute_length_to_breadth(wind_kmh: float, cfg: Settings) -> float:
    return 1.0 + cfg.SPREAD_LB_WIND_COEFF * wind_kmh


def build_spread_polygon(
    footprint_wgs84: Polygon,
    ref_lat: float,
    ref_lon: float,
    downwind_bearing_deg: float,
    head_km: float,
    backing_km: float,
    lb: float,
) -> Polygon:
    """Project footprint forward with an elliptical wind-coupled spread kernel."""
    local_fp = to_local_km(footprint_wgs84, ref_lat, ref_lon)
    theta = math.radians(downwind_bearing_deg)
    # Compass bearing clockwise from North -> (ux=east, uy=north)
    ux = math.sin(theta)
    uy = math.cos(theta)
    # Perpendicular right vector
    px = math.cos(theta)
    py = -math.sin(theta)

    a = (head_km + backing_km) / 2.0
    b = a / max(1.0, lb)
    c = (head_km - backing_km) / 2.0

    shifted_geoms = [local_fp]
    steps = 24
    for i in range(steps):
        phi = 2.0 * math.pi * i / steps
        dx_local = c + a * math.cos(phi)
        dy_local = b * math.sin(phi)
        dx = dx_local * ux + dy_local * px
        dy = dx_local * uy + dy_local * py
        shifted_geoms.append(affinity.translate(local_fp, xoff=dx, yoff=dy))

    unioned = unary_union(shifted_geoms).convex_hull
    wgs = to_wgs84(unioned, ref_lat, ref_lon)
    if not isinstance(wgs, Polygon):
        wgs = wgs.convex_hull
    return wgs


def _raycast_along_bearing_km(
    local_fp: Polygon,
    local_gf: Polygon,
    downwind_bearing_deg: float,
    max_ray_km: float = 250.0,
) -> float | None:
    """Measure shortest distance from incident footprint boundary to geofence along spread ray."""
    theta = math.radians(downwind_bearing_deg)
    ux = math.sin(theta)
    uy = math.cos(theta)

    coords = list(local_fp.exterior.coords)
    # Also include centroid
    c = local_fp.centroid
    sample_pts = [(float(c.x), float(c.y))] + [(float(x), float(y)) for x, y in coords[::2]]

    best: float | None = None
    for sx, sy in sample_pts:
        ray = LineString([(sx, sy), (sx + max_ray_km * ux, sy + max_ray_km * uy)])
        inter = ray.intersection(local_gf)
        if inter.is_empty:
            continue
        # Distance from ray start on footprint to closest point of intersection on geofence
        dist = float(inter.distance(local_fp))
        if best is None or dist < best:
            best = dist
    return best


def compute_incident_spread_and_threats(
    db: Session,
    incident: Incident,
    at_time: datetime | None = None,
    settings: Settings | None = None,
) -> tuple[EnvSample, list[SpreadProjection], list[ThreatAssessment]]:
    """Compute and persist 1h/3h/6h spread projections and geofence ETI threats."""
    cfg = settings or get_settings()
    ref_time = at_time or incident.last_seen
    if ref_time.tzinfo is None:
        ref_time = ref_time.replace(tzinfo=UTC)

    env = sample_environment(db, incident.centroid_lat, incident.centroid_lon, ref_time, cfg)
    rate_kmh = compute_head_rate_kmh(
        env.wind_speed_kmh, env.terrain_slope_deg, env.fuel_dryness_index, cfg
    )
    lb = compute_length_to_breadth(env.wind_speed_kmh, cfg)

    db.execute(delete(SpreadProjection).where(SpreadProjection.incident_id == incident.id))
    db.execute(delete(ThreatAssessment).where(ThreatAssessment.incident_id == incident.id))

    projections: list[SpreadProjection] = []
    proj_by_horizon: dict[float, Polygon] = {}
    for h in sorted(cfg.SPREAD_HORIZONS_HOURS):
        head_km = rate_kmh * h
        backing_km = head_km / (lb**2)
        poly = build_spread_polygon(
            incident.footprint_geom,
            incident.centroid_lat,
            incident.centroid_lon,
            env.downwind_bearing_deg,
            head_km,
            backing_km,
            lb,
        )
        proj_by_horizon[h] = poly
        sp = SpreadProjection(
            incident_id=incident.id,
            horizon_hours=float(h),
            reference_time=ref_time,
            grid_id=env.grid_id,
            wind_speed_kmh=env.wind_speed_kmh,
            wind_bearing_deg=env.wind_bearing_deg,
            downwind_bearing_deg=env.downwind_bearing_deg,
            terrain_slope_deg=env.terrain_slope_deg,
            fuel_dryness_index=env.fuel_dryness_index,
            spread_rate_kmh=round(rate_kmh, 4),
            length_to_breadth=round(lb, 3),
            head_distance_km=round(head_km, 3),
            backing_distance_km=round(backing_km, 3),
            area_km2=round(geom_area_km2(poly), 4),
            boundary_status="estimated",
            geom=poly,
        )
        db.add(sp)
        projections.append(sp)

    # Assess all geofences
    geofences = db.execute(select(Geofence)).scalars().all()
    local_fp = to_local_km(incident.footprint_geom, incident.centroid_lat, incident.centroid_lon)

    poly_1h = proj_by_horizon.get(1.0)
    poly_3h = proj_by_horizon.get(3.0)
    poly_6h = proj_by_horizon.get(6.0)

    threats: list[ThreatAssessment] = []
    for gf in geofences:
        intersects_now = bool(incident.footprint_geom.intersects(gf.geom))
        intersects_1h = bool(poly_1h is not None and poly_1h.intersects(gf.geom))
        intersects_3h = bool(poly_3h is not None and poly_3h.intersects(gf.geom))
        intersects_6h = bool(poly_6h is not None and poly_6h.intersects(gf.geom))

        local_gf = to_local_km(gf.geom, incident.centroid_lat, incident.centroid_lon)
        if intersects_now:
            dist_km = 0.0
            eti_hours: float | None = 0.0
        else:
            ray_dist = _raycast_along_bearing_km(local_fp, local_gf, env.downwind_bearing_deg)
            edge_dist = float(local_fp.distance(local_gf))
            if ray_dist is not None:
                dist_km = ray_dist
                eti_hours = round(dist_km / rate_kmh, 3) if rate_kmh > 0 else None
            elif intersects_1h or intersects_3h or intersects_6h:
                dist_km = edge_dist
                eti_hours = round(dist_km / rate_kmh, 3) if rate_kmh > 0 else None
            else:
                dist_km = edge_dist
                eti_hours = None

        threats.append(
            ThreatAssessment(
                incident_id=incident.id,
                geofence_id=gf.id,
                zone_id=gf.zone_id,
                zone_name=gf.name,
                priority=gf.priority,
                priority_rank=gf.priority_rank,
                intersects_now=intersects_now,
                intersects_1h=intersects_1h,
                intersects_3h=intersects_3h,
                intersects_6h=intersects_6h,
                distance_km=round(dist_km, 3),
                eti_hours=eti_hours,
                downwind_bearing_deg=env.downwind_bearing_deg,
                spread_rate_kmh=round(rate_kmh, 4),
            )
        )

    threats.sort(
        key=lambda t: (
            t.eti_hours is None,
            t.eti_hours if t.eti_hours is not None else 1e9,
            t.priority_rank,
            t.distance_km,
        )
    )
    db.add_all(threats)
    db.commit()
    return env, projections, threats
