"""Read the pinned membership and contemporaneous context from the caller's snapshot."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, text

from app.db.models import ClusterAssignment, Detection, Environment, Raw, Run
from app.ingestion.validation import timestamp

from .features import EnvironmentFeatures, Geography, Member, distance_km

WIND_KM = 25
WIND_HOURS = 3
EVENT_KM = 5
EVENT_HOURS = 6
EVENT_SOURCES = ("mentor.eonet", "nasa.eonet")


def members_by_cluster(db, run_id):
    d, a = Detection, ClusterAssignment
    stmt = (
        select(
            a.cluster_id,
            d.id,
            d.detection_id,
            func.ST_X(d.geom),
            func.ST_Y(d.geom),
            d.acq_time,
            d.frp_mw,
            d.confidence_numeric,
            d.confidence_label,
            d.daynight,
            d.satellite,
        )
        .join(a, a.detection_fk == d.id)
        .where(a.run_id == run_id, a.role.in_(("core", "border")))
        .order_by(a.cluster_id, d.detection_id)
    )
    groups = {}
    for cluster_id, *row in db.execute(stmt):
        groups.setdefault(cluster_id, []).append(Member(*row))
    return groups


@dataclass(frozen=True)
class GridPoint:
    source: str
    grid_id: str
    time: datetime
    lon: float
    lat: float
    wind_speed_kmh: float
    wind_bearing_deg: float
    terrain_slope_deg: float
    fuel_dryness_index: float


def load_grid(db):
    e = Environment
    stmt = select(
        e.source,
        e.grid_id,
        e.timestamp,
        func.ST_X(e.geom),
        func.ST_Y(e.geom),
        e.wind_speed_kmh,
        e.wind_bearing_deg,
        e.terrain_slope_deg,
        e.fuel_dryness_index,
        Raw.payload,
    ).join(Raw, Raw.id == e.raw_id)
    grid, originals = {}, {}
    for *row, original in db.execute(stmt):
        key = tuple(row[:3])
        grid[key] = GridPoint(*row)
        originals[key] = original
    duplicates = (
        select(Run.source_name, Raw.payload)
        .join(Raw, Raw.run_id == Run.run_id)
        .where(Raw.kind == "environment", Raw.outcome == "duplicate")
    )
    conflicts = set()
    for source, payload in db.execute(duplicates):
        key = source, payload["grid_id"].strip(), timestamp(payload["timestamp"])
        if key in originals and payload != originals[key]:
            conflicts.add(key)
    return [point for key, point in grid.items() if key not in conflicts], len(
        conflicts
    )


def match_grid(points, lon, lat, cutoff):
    candidates = []
    for p in points:
        age = (cutoff - p.time).total_seconds() / 3600
        if 0 <= age <= WIND_HOURS:
            km = distance_km(lon, lat, p.lon, p.lat)
            if km <= WIND_KM:
                candidates.append((km, age, p.source, p.grid_id, p))
    if not candidates:
        return EnvironmentFeatures(), None
    km, age, _, _, p = min(candidates, key=lambda item: item[:4])
    return EnvironmentFeatures(
        wind_speed_kmh=p.wind_speed_kmh,
        wind_bearing_deg=p.wind_bearing_deg,
        wind_age_hours=age,
        wind_distance_km=km,
        terrain_slope_deg=p.terrain_slope_deg,
        fuel_dryness_index=p.fuel_dryness_index,
    ), dict(source=p.source, grid_id=p.grid_id, observed_at=p.time.isoformat())


def geofences(db, run_id, cluster_id):
    # Use only actual member locations. A rectangle would fill unobserved gaps.
    row = db.execute(
        text("""
        WITH footprint AS (
          SELECT ST_Collect(d.geom)::geography AS g FROM thermal_detections d
          JOIN cluster_assignments a ON a.detection_fk=d.id
          WHERE a.run_id=:run AND a.cluster_id=:cluster
        ), distances AS (
          SELECT ST_Distance(f.g, z.geom::geography) AS meters
          FROM protected_geofences z CROSS JOIN footprint f
        )
        SELECT count(*), count(*) FILTER (WHERE meters=0), min(meters)/1000
        FROM distances
    """),
        {"run": run_id, "cluster": cluster_id},
    ).one()
    if row[0] == 0:
        return Geography()
    return Geography(
        intersects_protected_zone=row[1] > 0,
        intersected_zone_count=row[1],
        nearest_zone_km=row[2],
    )


def event_matches(db, candidate):
    """Keep every eligible event geometry. Pick one witness satisfying BOTH limits."""
    sql = text("""
        WITH members AS MATERIALIZED (
          SELECT d.detection_id, d.acq_time, d.geom::geography AS g
          FROM cluster_assignments a JOIN thermal_detections d ON d.id=a.detection_fk
          WHERE a.run_id=:run AND a.cluster_id=:cluster
        ), bounds AS MATERIALIZED (
          SELECT c.geom::geography AS center,
            (SELECT max(ST_Distance(c.geom::geography,m.g)) FROM members m) AS radius
          FROM candidate_clusters c WHERE c.run_id=:run AND c.cluster_id=:cluster
        ), nearby AS MATERIALIZED (
          SELECT e.source, e.event_id, e.categories, o.fingerprint, o.observed_at,
                 o.geom::geography AS g
          FROM event_geometries o JOIN natural_events e ON e.id=o.event_fk
          CROSS JOIN bounds b
          WHERE e.source IN (:mentor,:nasa) AND o.observed_at BETWEEN :start AND :end
          AND ST_DWithin(o.geom::geography,b.center,b.radius+:meters)
        )
        SELECT e.source AS label_source, e.event_id, e.categories, e.fingerprint,
               e.observed_at, witness.detection_id, witness.acq_time, witness.meters,
               witness.delta_seconds
        FROM nearby e CROSS JOIN LATERAL (
          SELECT m.detection_id, m.acq_time, ST_Distance(m.g,e.g) AS meters,
                 extract(epoch FROM e.observed_at-m.acq_time)::float8 AS delta_seconds
          FROM members m WHERE m.acq_time BETWEEN e.observed_at-:window AND e.observed_at+:window
            AND ST_DWithin(m.g,e.g,:meters)
          ORDER BY meters, abs(extract(epoch FROM e.observed_at-m.acq_time)), m.detection_id
          LIMIT 1
        ) witness ORDER BY e.source, e.event_id, e.fingerprint
    """)
    window = timedelta(hours=EVENT_HOURS)
    args = dict(
        run=candidate.run_id,
        cluster=candidate.cluster_id,
        meters=EVENT_KM * 1000,
        start=candidate.first_at - window,
        end=candidate.last_at + window,
        window=window,
        mentor=EVENT_SOURCES[0],
        nasa=EVENT_SOURCES[1],
    )
    matches = []
    for result in db.execute(sql, args).mappings():
        row = dict(result)
        for key in ("observed_at", "acq_time"):
            row[key] = row[key].isoformat()
        ids = {c["id"] for c in row["categories"]}
        matches.append(
            dict(
                cluster_id=str(candidate.cluster_id),
                **row,
                match_method="member_to_dated_event_geometry",
                match_quality="weak",
                verified=False,
                proposed_label="wildfire" if ids == {"wildfires"} else None,
            )
        )
    return matches
