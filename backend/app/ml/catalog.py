"""Read pinned cluster membership and contemporaneous context from OEW catalog models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from shapely.geometry import MultiPoint, Point
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.geo import km_per_deg_lat, km_per_deg_lon, to_local_km
from app.models import (
    EonetEvent,
    Geofence,
    HeatSource,
    Incident,
    ThermalDetection,
    WindTerrainGrid,
)

from .features import EnvironmentFeatures, Geography, Member, distance_km

WIND_KM = 25.0
WIND_HOURS = 3.0
EVENT_KM = 5.0
EVENT_HOURS = 6.0


def ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def detection_to_member(d: ThermalDetection) -> Member:
    conf_lvl = d.confidence_level.lower() if d.confidence_level else None
    return Member(
        key=d.id,
        detection_id=d.detection_id,
        lon=d.longitude,
        lat=d.latitude,
        time=ensure_utc(d.acq_time),
        frp=d.frp_mw,
        confidence_numeric=d.confidence_pct,
        confidence_label=conf_lvl,
        daynight=d.daynight,
        satellite=d.satellite,
    )


def members_for_incident(db: Session, incident_id: int) -> list[Member]:
    rows = (
        db.execute(
            select(ThermalDetection)
            .where(ThermalDetection.incident_id == incident_id)
            .order_by(ThermalDetection.acq_time.asc(), ThermalDetection.detection_id.asc())
        )
        .scalars()
        .all()
    )
    return [detection_to_member(r) for r in rows]


def members_by_incident(
    db: Session, incident_ids: list[int] | None = None
) -> dict[int, list[Member]]:
    stmt = select(ThermalDetection).where(ThermalDetection.incident_id.is_not(None))
    if incident_ids is not None:
        if not incident_ids:
            return {}
        stmt = stmt.where(ThermalDetection.incident_id.in_(incident_ids))
    stmt = stmt.order_by(ThermalDetection.incident_id.asc(), ThermalDetection.detection_id.asc())
    groups: dict[int, list[Member]] = {}
    for det in db.execute(stmt).scalars().all():
        if det.incident_id is not None:
            groups.setdefault(det.incident_id, []).append(detection_to_member(det))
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


def load_grid(db: Session) -> tuple[list[GridPoint], int]:
    """Load non-conflicting WindTerrainGrid observations for ML feature lookup."""
    rows = (
        db.execute(
            select(WindTerrainGrid).order_by(
                WindTerrainGrid.grid_id.asc(), WindTerrainGrid.timestamp.asc()
            )
        )
        .scalars()
        .all()
    )
    grid: dict[tuple[str, str, datetime], GridPoint] = {}
    conflicts = 0
    for r in rows:
        ts = ensure_utc(r.timestamp)
        source = "override" if r.is_override else "wind_terrain_grid"
        key = (source, r.grid_id, ts)
        pt = GridPoint(
            source=source,
            grid_id=r.grid_id,
            time=ts,
            lon=r.longitude,
            lat=r.latitude,
            wind_speed_kmh=r.wind_speed_kmh,
            wind_bearing_deg=r.wind_bearing_deg,
            terrain_slope_deg=r.terrain_slope_deg,
            fuel_dryness_index=r.fuel_dryness_index,
        )
        if key in grid and grid[key] != pt:
            conflicts += 1
        else:
            grid[key] = pt
    return list(grid.values()), conflicts


def match_grid(
    points: list[GridPoint], lon: float, lat: float, cutoff: datetime
) -> tuple[EnvironmentFeatures, dict | None]:
    cutoff_utc = ensure_utc(cutoff)
    candidates = []
    for p in points:
        age = (cutoff_utc - ensure_utc(p.time)).total_seconds() / 3600.0
        if 0 <= age <= WIND_HOURS:
            km = distance_km(lon, lat, p.lon, p.lat)
            if km <= WIND_KM:
                candidates.append((km, age, p.source, p.grid_id, p))
    if not candidates:
        return EnvironmentFeatures(), None
    km, age, _, _, p = min(candidates, key=lambda item: item[:4])
    return (
        EnvironmentFeatures(
            wind_speed_kmh=p.wind_speed_kmh,
            wind_bearing_deg=p.wind_bearing_deg,
            wind_age_hours=age,
            wind_distance_km=km,
            terrain_slope_deg=p.terrain_slope_deg,
            fuel_dryness_index=p.fuel_dryness_index,
        ),
        dict(source=p.source, grid_id=p.grid_id, observed_at=ensure_utc(p.time).isoformat()),
    )


def geofences_for_members(
    db: Session,
    members: list[Member],
    ref_lon: float,
    ref_lat: float,
) -> Geography:
    """Compute Geography protected-zone & industrial proximity context cleanly on SQLite & PostGIS."""
    geofence_rows = db.execute(select(Geofence)).scalars().all()
    heat_sources = db.execute(select(HeatSource)).scalars().all()

    nearest_ind_km: float | None = None
    for hs in heat_sources:
        d_km = distance_km(ref_lon, ref_lat, hs.centroid_lon, hs.centroid_lat)
        if nearest_ind_km is None or d_km < nearest_ind_km:
            nearest_ind_km = d_km

    if not geofence_rows or not members:
        return Geography(
            nearest_industrial_site_km=round(nearest_ind_km, 4)
            if nearest_ind_km is not None
            else None
        )

    pts = MultiPoint([(p.lon, p.lat) for p in members if p.lon is not None and p.lat is not None])
    local_pts = to_local_km(pts, ref_lat, ref_lon)

    intersected = 0
    min_km: float | None = None
    for gf in geofence_rows:
        local_gf = to_local_km(gf.geom, ref_lat, ref_lon)
        d_km = float(local_pts.distance(local_gf))
        if d_km == 0.0:
            intersected += 1
        if min_km is None or d_km < min_km:
            min_km = d_km

    return Geography(
        intersects_protected_zone=intersected > 0,
        intersected_zone_count=intersected,
        nearest_zone_km=round(min_km, 4) if min_km is not None else None,
        nearest_industrial_site_km=round(nearest_ind_km, 4) if nearest_ind_km is not None else None,
    )


def event_matches_for_incident(db: Session, inc: Incident, members: list[Member]) -> list[dict]:
    """Find EONET events matching member coordinates & timestamps within EVENT_KM & EVENT_HOURS."""
    if not members:
        return []
    first_at = min(p.utc for p in members)
    last_at = max(p.utc for p in members)
    window = timedelta(hours=EVENT_HOURS)
    events = (
        db.execute(
            select(EonetEvent).where(
                EonetEvent.event_date.is_not(None),
                EonetEvent.event_date >= first_at - window,
                EonetEvent.event_date <= last_at + window,
            )
        )
        .scalars()
        .all()
    )
    kx = km_per_deg_lon(inc.centroid_lat)
    ky = km_per_deg_lat()
    local_members: list[tuple[Member, float, float, Point]] = [
        (
            p,
            (p.lon - inc.centroid_lon) * kx,
            (p.lat - inc.centroid_lat) * ky,
            Point((p.lon - inc.centroid_lon) * kx, (p.lat - inc.centroid_lat) * ky),
        )
        for p in members
    ]
    m_xs = [item[1] for item in local_members]
    m_ys = [item[2] for item in local_members]
    m_min_x, m_max_x = min(m_xs) - EVENT_KM, max(m_xs) + EVENT_KM
    m_min_y, m_max_y = min(m_ys) - EVENT_KM, max(m_ys) + EVENT_KM
    max_delta_s = EVENT_HOURS * 3600.0

    matches = []
    for ev in events:
        if ev.event_date is None:
            continue
        ev_time = ensure_utc(ev.event_date)
        local_ev = to_local_km(ev.geom, inc.centroid_lat, inc.centroid_lon)
        ev_min_x, ev_min_y, ev_max_x, ev_max_y = local_ev.bounds
        if ev_max_x < m_min_x or ev_min_x > m_max_x or ev_max_y < m_min_y or ev_min_y > m_max_y:
            continue
        pad_min_x = ev_min_x - EVENT_KM
        pad_max_x = ev_max_x + EVENT_KM
        pad_min_y = ev_min_y - EVENT_KM
        pad_max_y = ev_max_y + EVENT_KM
        best: tuple[float, float, str, datetime] | None = None
        for p, px, py, local_p in local_members:
            if px < pad_min_x or px > pad_max_x or py < pad_min_y or py > pad_max_y:
                continue
            delta_s = (ev_time - p.utc).total_seconds()
            if abs(delta_s) > max_delta_s:
                continue
            km = float(local_p.distance(local_ev))
            if km <= EVENT_KM:
                cand = (km, abs(delta_s), p.detection_id, p.utc)
                if best is None or cand[:3] < best[:3]:
                    best = cand
        if best is not None:
            cat_id = (ev.category or "").lower()
            matches.append(
                dict(
                    cluster_id=inc.incident_code,
                    label_source="nasa.eonet",
                    event_id=ev.event_id,
                    title=ev.title,
                    category=ev.category,
                    observed_at=ev_time.isoformat(),
                    detection_id=best[2],
                    acq_time=best[3].isoformat(),
                    meters=round(best[0] * 1000.0, 2),
                    delta_seconds=round((ev_time - best[3]).total_seconds(), 2),
                    match_method="member_to_dated_event_geometry",
                    match_quality="weak",
                    verified=False,
                    proposed_label="wildfire" if cat_id == "wildfires" else None,
                )
            )
    matches.sort(key=lambda m: (m["label_source"], m["event_id"]))
    return matches
