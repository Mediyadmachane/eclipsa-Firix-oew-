from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from shapely.geometry import Point, Polygon, shape
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.engines.spread import (
    compute_head_rate_kmh,
    compute_incident_spread_and_threats,
    resolve_downwind_bearing,
)
from app.models import Geofence, Incident, WindTerrainGrid


def _seed_spread_fixture(db: Session) -> Incident:
    t0 = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
    # Incident centered at (lat=36.60, lon=4.20)
    fp = Polygon(
        [
            (4.19, 36.59),
            (4.21, 36.59),
            (4.21, 36.61),
            (4.19, 36.61),
            (4.19, 36.59),
        ]
    )
    inc = Incident(
        incident_code="INC-TEST-01",
        name="Kabylie Test Incident",
        status="ACTIVE",
        severity="HIGH",
        boundary_status="estimated",
        centroid_lat=36.60,
        centroid_lon=4.20,
        footprint_geom=fp,
        area_km2=3.9,
        detection_count=15,
        total_frp_mw=450.0,
        max_frp_mw=80.0,
        first_seen=t0 - timedelta(hours=2),
        last_seen=t0,
    )
    db.add(inc)

    # Wind grid at 36.60, 4.20: wind FROM 270 deg (West) at 25 km/h => blows EAST (90 deg)
    db.add(
        WindTerrainGrid(
            grid_id="G_KAB",
            latitude=36.60,
            longitude=4.20,
            geom=Point(4.20, 36.60),
            timestamp=t0 - timedelta(minutes=30),
            wind_speed_kmh=20.0,
            wind_bearing_deg=270.0,
            terrain_slope_deg=10.0,
            fuel_dryness_index=0.8,
            raw_payload={},
        )
    )
    db.add(
        WindTerrainGrid(
            grid_id="G_KAB",
            latitude=36.60,
            longitude=4.20,
            geom=Point(4.20, 36.60),
            timestamp=t0 + timedelta(minutes=30),
            wind_speed_kmh=30.0,
            wind_bearing_deg=270.0,
            terrain_slope_deg=10.0,
            fuel_dryness_index=0.8,
            raw_payload={},
        )
    )

    # Geofence 1: directly East (downwind ~ 5 km east of centroid) - HIGH priority
    db.add(
        Geofence(
            zone_id="GF_EAST_DOWNWIND",
            name="East Forest Reserve",
            category="forest",
            priority="HIGH",
            priority_rank=2,
            geom=Polygon(
                [
                    (4.26, 36.57),
                    (4.32, 36.57),
                    (4.32, 36.63),
                    (4.26, 36.63),
                    (4.26, 36.57),
                ]
            ),
            raw_payload={},
        )
    )
    # Geofence 2: directly West (upwind) - CRITICAL priority, not in downwind path
    db.add(
        Geofence(
            zone_id="GF_WEST_UPWIND",
            name="West Village",
            category="settlement",
            priority="CRITICAL",
            priority_rank=1,
            geom=Polygon(
                [
                    (4.02, 36.57),
                    (4.08, 36.57),
                    (4.08, 36.63),
                    (4.02, 36.63),
                    (4.02, 36.57),
                ]
            ),
            raw_payload={},
        )
    )
    db.commit()
    db.refresh(inc)
    return inc


def test_bearing_convention_and_downwind_spread(db_session: Session) -> None:
    # Meteorological "from" 270 deg (West wind) -> spreads East (90 deg)
    assert resolve_downwind_bearing(270.0, "from") == 90.0
    assert resolve_downwind_bearing(236.0, "from") == 56.0
    assert resolve_downwind_bearing(236.0, "to") == 236.0

    inc = _seed_spread_fixture(db_session)
    cfg = Settings(WIND_BEARING_CONVENTION="from")
    env, projections, threats = compute_incident_spread_and_threats(db_session, inc, settings=cfg)

    # Interpolated wind speed midway between 20 and 30 km/h is 25 km/h
    assert abs(env.wind_speed_kmh - 25.0) < 0.01
    assert env.downwind_bearing_deg == 90.0

    expected_rate = compute_head_rate_kmh(25.0, 10.0, 0.8, cfg)
    # Formula check: 0.5 * (1 + 2.0) * (1 + 0.3) * (0.5 + 0.8) = 0.5 * 3 * 1.3 * 1.3 = 2.535 km/h
    assert abs(expected_rate - 2.535) < 1e-4

    assert [p.horizon_hours for p in projections] == [1.0, 3.0, 6.0]
    for p in projections:
        assert p.boundary_status == "estimated"
        poly = p.geom
        # Spread polygon extends further East than West relative to centroid lon=4.20
        min_x, _, max_x, _ = poly.bounds
        east_ext = max_x - 4.20
        west_ext = 4.20 - min_x
        assert east_ext > west_ext * 2.0

    # Downwind geofence has a finite ETI and intersects 3h/6h; upwind has eti_hours=None
    east_t = next(t for t in threats if t.zone_id == "GF_EAST_DOWNWIND")
    west_t = next(t for t in threats if t.zone_id == "GF_WEST_UPWIND")
    assert east_t.eti_hours is not None and east_t.eti_hours < 3.0
    assert east_t.intersects_3h is True
    assert west_t.eti_hours is None
    assert threats[0].zone_id == "GF_EAST_DOWNWIND"


def test_phase3_endpoints(client: TestClient, db_session: Session) -> None:
    inc = _seed_spread_fixture(db_session)
    sp = client.get(f"/api/v1/incidents/{inc.id}/spread")
    assert sp.status_code == 200
    body = sp.json()
    assert len(body["horizons"]) == 3
    assert body["bearing_convention"] == "from"
    assert shape(body["horizons"][0]["geometry"]).is_valid

    th = client.get(f"/api/v1/incidents/{inc.id}/threats", params={"only_at_risk": True})
    assert th.status_code == 200
    threats = th.json()["threats"]
    assert len(threats) == 1
    assert threats[0]["zone_id"] == "GF_EAST_DOWNWIND"
