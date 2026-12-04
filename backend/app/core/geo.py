from __future__ import annotations

import math

import numpy as np
from shapely import transform as shapely_transform
from shapely.geometry import MultiPoint, Point, Polygon
from shapely.geometry.base import BaseGeometry

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS84 points in kilometers."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def km_per_deg_lon(lat: float) -> float:
    return 111.320 * max(0.05, math.cos(math.radians(lat)))


def km_per_deg_lat() -> float:
    return 110.574


def to_local_km(geom: BaseGeometry, ref_lat: float, ref_lon: float) -> BaseGeometry:
    """Project WGS84 (lon, lat) geometry into local tangent-plane kilometers."""
    kx = km_per_deg_lon(ref_lat)
    ky = km_per_deg_lat()
    return shapely_transform(
        geom,
        lambda coords: np.column_stack(
            ((coords[:, 0] - ref_lon) * kx, (coords[:, 1] - ref_lat) * ky)
        ),
    )


def to_wgs84(geom_km: BaseGeometry, ref_lat: float, ref_lon: float) -> BaseGeometry:
    """Inverse local tangent-plane kilometers back to WGS84 (lon, lat)."""
    kx = km_per_deg_lon(ref_lat)
    ky = km_per_deg_lat()
    return shapely_transform(
        geom_km,
        lambda coords: np.column_stack((ref_lon + coords[:, 0] / kx, ref_lat + coords[:, 1] / ky)),
    )


def build_estimated_footprint(
    points_lat_lon: list[tuple[float, float]],
    pixel_half_width_km: float = 0.375,
) -> tuple[Polygon, float, float, float]:
    """Build an estimated operational footprint polygon from detection points.

    Uses concave hull when >= 4 points (falling back to convex hull), buffered by
    pixel_half_width_km in local metric coordinates.
    Returns (wgs84_polygon, area_km2, centroid_lat, centroid_lon).
    """
    if not points_lat_lon:
        raise ValueError("Cannot build footprint from empty point list")

    ref_lat = sum(p[0] for p in points_lat_lon) / len(points_lat_lon)
    ref_lon = sum(p[1] for p in points_lat_lon) / len(points_lat_lon)

    local_pts = [
        Point((lon - ref_lon) * km_per_deg_lon(ref_lat), (lat - ref_lat) * km_per_deg_lat())
        for lat, lon in points_lat_lon
    ]
    mp = MultiPoint(local_pts)

    if len(local_pts) >= 4:
        try:
            from shapely import concave_hull

            hull = concave_hull(mp, ratio=0.35, allow_holes=False)
            if hull.is_empty or hull.geom_type not in ("Polygon", "MultiPolygon"):
                hull = mp.convex_hull
        except Exception:
            hull = mp.convex_hull
    else:
        hull = mp.convex_hull

    buffered = hull.buffer(pixel_half_width_km, quad_segs=8)
    if buffered.geom_type == "MultiPolygon":
        buffered = max(buffered.geoms, key=lambda g: g.area)

    area_km2 = float(buffered.area)
    wgs_poly = to_wgs84(buffered, ref_lat, ref_lon)
    if not isinstance(wgs_poly, Polygon):
        wgs_poly = wgs_poly.convex_hull
    centroid = wgs_poly.centroid
    return wgs_poly, area_km2, float(centroid.y), float(centroid.x)


def geom_area_km2(geom: BaseGeometry) -> float:
    c = geom.centroid
    local = to_local_km(geom, float(c.y), float(c.x))
    return float(local.area)


def destination_point(
    lat: float, lon: float, bearing_deg: float, distance_km: float
) -> tuple[float, float]:
    """Compute (lat, lon) after moving distance_km along clockwise bearing from North."""
    brng = math.radians(bearing_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)
    ang = distance_km / EARTH_RADIUS_KM

    lat2 = math.asin(
        math.sin(lat1) * math.cos(ang) + math.cos(lat1) * math.sin(ang) * math.cos(brng)
    )
    lon2 = lon1 + math.atan2(
        math.sin(brng) * math.sin(ang) * math.cos(lat1),
        math.cos(ang) - math.sin(lat1) * math.sin(lat2),
    )
    return math.degrees(lat2), (math.degrees(lon2) + 540.0) % 360.0 - 180.0


def initial_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Clockwise bearing from North (0-360) from point 1 to point 2."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    y = math.sin(dlon) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
