from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from shapely.geometry import Point, Polygon
from sqlalchemy.orm import Session

from app.models import Geofence, Incident, ThermalDetection, UavDepot, WindTerrainGrid


def _seed_adaptation_scenario(db: Session) -> tuple[Incident, UavDepot]:
    t0 = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
    depot = UavDepot(
        depot_id="DEPOT-TIZI",
        name="Tizi Ouzou Forward Base",
        latitude=36.71,
        longitude=4.05,
        geom=Point(4.05, 36.71),
        uav_model="OEW-Falcon-V2",
        max_battery_min=55.0,
        cruise_airspeed_kmh=65.0,
        sensor_swath_m=450.0,
        max_safe_wind_kmh=42.0,
        mandatory_rtb_reserve_pct=20.0,
        raw_payload={},
    )
    inc = Incident(
        incident_code="INC-ADAPT-01",
        name="Kabylie Dynamic Test",
        status="ACTIVE",
        severity="MEDIUM",
        boundary_status="estimated",
        centroid_lat=36.66,
        centroid_lon=4.22,
        footprint_geom=Polygon(
            [(4.21, 36.65), (4.23, 36.65), (4.23, 36.67), (4.21, 36.67), (4.21, 36.65)]
        ),
        area_km2=3.9,
        detection_count=5,
        total_frp_mw=200.0,
        max_frp_mw=50.0,
        first_seen=t0 - timedelta(hours=1),
        last_seen=t0,
    )
    db.add_all([depot, inc])
    db.flush()

    for k in range(5):
        lat = 36.655 + (k % 2) * 0.01
        lon = 4.215 + (k // 2) * 0.006
        db.add(
            ThermalDetection(
                detection_id=f"BASE_DET_{k}",
                source="firms_offline",
                latitude=lat,
                longitude=lon,
                geom=Point(lon, lat),
                acq_time=t0 - timedelta(minutes=10 * k),
                acq_time_raw=t0.isoformat(),
                frp_mw=40.0,
                confidence_raw="high",
                confidence_level="high",
                confidence_pct=None,
                satellite="VIIRS_SNPP",
                daynight="D",
                is_partial=False,
                classification="WILDFIRE_CANDIDATE",
                incident_id=inc.id,
                raw_payload={},
            )
        )

    db.add(
        WindTerrainGrid(
            grid_id="G_KAB",
            latitude=36.66,
            longitude=4.22,
            geom=Point(4.22, 36.66),
            timestamp=t0,
            wind_speed_kmh=15.0,
            wind_bearing_deg=236.0,
            terrain_slope_deg=10.0,
            fuel_dryness_index=0.8,
            raw_payload={},
        )
    )
    db.add(
        Geofence(
            zone_id="GF_KAB",
            name="Djurdjura Reserve",
            category="forest",
            priority="CRITICAL",
            priority_rank=1,
            geom=Polygon(
                [(4.25, 36.63), (4.30, 36.63), (4.30, 36.68), (4.25, 36.68), (4.25, 36.63)]
            ),
            raw_payload={},
        )
    )
    db.commit()
    return inc, depot


def test_phase6_reactive_reroute_and_abort(client: TestClient, db_session: Session) -> None:
    inc, depot = _seed_adaptation_scenario(db_session)
    t0 = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)

    # Create and start active UAV mission
    m_resp = client.post(
        "/api/v1/uav/missions", json={"incident_id": inc.id, "depot_id": depot.depot_id}
    )
    assert m_resp.status_code == 200
    mission_id = m_resp.json()["id"]
    assert client.post(f"/api/v1/uav/missions/{mission_id}/start").status_code == 200
    assert (
        client.post(
            f"/api/v1/uav/missions/{mission_id}/tick", json={"sim_seconds": 180.0}
        ).status_code
        == 200
    )

    # 1. Inject synthetic detections expanding the fire + verify sub-second adaptation -> REROUTE
    start_ts = time.perf_counter()
    inj1 = client.post(
        "/api/v1/events/inject",
        json={
            "event_time": (t0 + timedelta(minutes=10)).isoformat(),
            "synthetic_detections": [
                {"lat": 36.678, "lon": 4.242, "frp_mw": 140.0},
                {"lat": 36.682, "lon": 4.246, "frp_mw": 160.0},
                {"lat": 36.645, "lon": 4.240, "frp_mw": 120.0},
            ],
        },
    )
    elapsed = time.perf_counter() - start_ts
    assert elapsed < 3.0
    assert inj1.status_code == 200
    body1 = inj1.json()
    assert body1["incidents_recomputed"] >= 1
    assert any(d["decision"] == "REROUTE" for d in body1["decisions"])

    # 2. Inject moderate wind change (25 km/h) -> CONTINUE
    inj2 = client.post(
        "/api/v1/events/inject",
        json={
            "event_time": (t0 + timedelta(minutes=15)).isoformat(),
            "wind_override": {
                "grid_id": "G_KAB",
                "wind_speed_kmh": 25.0,
                "wind_bearing_deg": 250.0,
            },
        },
    )
    assert inj2.status_code == 200
    assert any(d["decision"] == "CONTINUE" for d in inj2.json()["decisions"])

    # 3. Inject severe wind (> 42 km/h max_safe_wind) -> ABORT_AND_RETURN
    inj3 = client.post(
        "/api/v1/events/inject",
        json={
            "event_time": (t0 + timedelta(minutes=20)).isoformat(),
            "wind_override": {
                "grid_id": "G_KAB",
                "wind_speed_kmh": 52.0,
                "wind_bearing_deg": 260.0,
            },
        },
    )
    assert inj3.status_code == 200
    assert any(d["decision"] == "ABORT_AND_RETURN" for d in inj3.json()["decisions"])

    m_after = client.get(f"/api/v1/uav/missions/{mission_id}").json()
    assert m_after["status"] == "RETURNING"
    assert m_after["current_phase"] == "RTB"

    # 4. Also test depot limit tightening -> GROUND on a newly planned mission
    # First lower wind back to 20 km/h, plan a new mission, then raise RTB reserve to 88% -> GROUND
    client.post(
        "/api/v1/events/inject",
        json={
            "wind_override": {"grid_id": "G_KAB", "wind_speed_kmh": 20.0, "wind_bearing_deg": 236.0}
        },
    )
    m2 = client.post(
        "/api/v1/uav/missions", json={"incident_id": inc.id, "depot_id": depot.depot_id}
    ).json()
    assert m2["status"] == "PLANNED"

    inj4 = client.post(
        "/api/v1/events/inject",
        json={"depot_update": {"depot_id": "DEPOT-TIZI", "mandatory_rtb_reserve_pct": 88.0}},
    )
    assert inj4.status_code == 200
    assert any(d["decision"] == "GROUND" for d in inj4.json()["decisions"])
