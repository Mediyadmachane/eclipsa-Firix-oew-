from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from shapely.geometry import Point, Polygon
from sqlalchemy.orm import Session

from app.core.geo import haversine_km
from app.engines.uav import compute_wind_triangle_leg, plan_uav_mission
from app.models import Incident, UavDepot, WindTerrainGrid


def _seed_uav_scenario(
    db: Session, wind_speed: float = 18.0
) -> tuple[Incident, Incident, UavDepot]:
    t0 = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
    depot = UavDepot(
        depot_id="DEPOT-TIZI",
        name="Tizi Ouzou UAV Base",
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
    # Kabylie incident (~18 km ESE of DEPOT-TIZI)
    kab = Incident(
        incident_code="INC-KAB-01",
        name="Kabylie Incident",
        status="ACTIVE",
        severity="HIGH",
        boundary_status="estimated",
        centroid_lat=36.66,
        centroid_lon=4.24,
        footprint_geom=Polygon(
            [(4.23, 36.65), (4.25, 36.65), (4.25, 36.67), (4.23, 36.67), (4.23, 36.65)]
        ),
        area_km2=3.9,
        detection_count=20,
        total_frp_mw=420.0,
        max_frp_mw=65.0,
        first_seen=t0 - timedelta(hours=2),
        last_seen=t0,
    )
    # Chlef / Ouarsenis incident (~250 km WSW of DEPOT-TIZI)
    chl = Incident(
        incident_code="INC-CHL-01",
        name="Chlef / Ouarsenis Incident",
        status="ACTIVE",
        severity="HIGH",
        boundary_status="estimated",
        centroid_lat=36.05,
        centroid_lon=1.38,
        footprint_geom=Polygon(
            [(1.37, 36.04), (1.39, 36.04), (1.39, 36.06), (1.37, 36.06), (1.37, 36.04)]
        ),
        area_km2=4.0,
        detection_count=18,
        total_frp_mw=380.0,
        max_frp_mw=55.0,
        first_seen=t0 - timedelta(hours=2),
        last_seen=t0,
    )
    db.add_all([depot, kab, chl])
    db.add(
        WindTerrainGrid(
            grid_id="G_KAB",
            latitude=36.66,
            longitude=4.24,
            geom=Point(4.24, 36.66),
            timestamp=t0,
            wind_speed_kmh=wind_speed,
            wind_bearing_deg=236.0,
            terrain_slope_deg=12.0,
            fuel_dryness_index=0.8,
            raw_payload={},
        )
    )
    db.add(
        WindTerrainGrid(
            grid_id="G_CHL",
            latitude=36.05,
            longitude=1.38,
            geom=Point(1.38, 36.05),
            timestamp=t0,
            wind_speed_kmh=wind_speed,
            wind_bearing_deg=236.0,
            terrain_slope_deg=14.0,
            fuel_dryness_index=0.85,
            raw_payload={},
        )
    )
    db.commit()
    return kab, chl, depot


def test_wind_triangle_headwind_tailwind_crosswind() -> None:
    # Flying East (90 deg) with wind blowing East (downwind=90 deg) at 20 km/h => pure tailwind
    tail_leg = compute_wind_triangle_leg(
        36.0,
        4.0,
        36.0,
        4.1,
        airspeed_kmh=65.0,
        wind_speed_kmh=20.0,
        downwind_bearing_deg=90.0,
        max_battery_min=55.0,
    )
    assert tail_leg.feasible
    assert abs(tail_leg.ground_speed_kmh - 85.0) < 0.2
    assert tail_leg.headwind_kmh < -19.5

    # Flying West (270 deg) with wind blowing East (90 deg) => pure headwind
    head_leg = compute_wind_triangle_leg(
        36.0,
        4.1,
        36.0,
        4.0,
        airspeed_kmh=65.0,
        wind_speed_kmh=20.0,
        downwind_bearing_deg=90.0,
        max_battery_min=55.0,
    )
    assert head_leg.feasible
    assert abs(head_leg.ground_speed_kmh - 45.0) < 0.2
    assert head_leg.headwind_kmh > 19.5

    # Flying North (0 deg) with wind blowing East (90 deg) => crosswind, positive/negative crab
    cross_leg = compute_wind_triangle_leg(
        36.0,
        4.0,
        36.1,
        4.0,
        airspeed_kmh=65.0,
        wind_speed_kmh=20.0,
        downwind_bearing_deg=90.0,
        max_battery_min=55.0,
    )
    assert cross_leg.feasible
    assert abs(cross_leg.crab_angle_deg) > 10.0


def test_uav_kabylie_feasible_and_chlef_nogo_by_range(db_session: Session) -> None:
    kab, chl, depot = _seed_uav_scenario(db_session, wind_speed=18.0)

    # Kabylie (~18 km from DEPOT-TIZI): round-trip ~36 km << max range (~48 km usable at 65 km/h)
    kab_plan = plan_uav_mission(db_session, kab, depot)
    assert kab_plan.feasible is True
    assert kab_plan.feasibility_status in ("GO", "PARTIAL")
    assert len(kab_plan.waypoints) >= 4
    assert kab_plan.planned_coverage_pct > 0

    # Chlef/Ouarsenis from DEPOT-TIZI: verify distance vs max usable flight range
    one_way_km = haversine_km(depot.latitude, depot.longitude, chl.centroid_lat, chl.centroid_lon)
    usable_flight_hours = (
        depot.max_battery_min * (1.0 - depot.mandatory_rtb_reserve_pct / 100.0)
    ) / 60.0
    max_one_way_range_km = 0.5 * depot.cruise_airspeed_kmh * usable_flight_hours
    assert one_way_km > 200.0
    assert one_way_km > max_one_way_range_km

    chl_plan = plan_uav_mission(db_session, chl, depot)
    assert chl_plan.feasible is False
    assert chl_plan.feasibility_status == "NO_GO"
    assert any(
        "RTB" in r or "range" in r.lower() or "battery" in r.lower() for r in chl_plan.reasons
    )


def test_uav_wind_above_max_safe_wind_nogo(db_session: Session) -> None:
    kab, _, depot = _seed_uav_scenario(db_session, wind_speed=48.0)
    plan = plan_uav_mission(db_session, kab, depot)
    assert plan.feasible is False
    assert plan.feasibility_status == "NO_GO"
    assert any("max safe wind" in r.lower() for r in plan.reasons)


def test_uav_mission_lifecycle_and_telemetry_tick(client: TestClient, db_session: Session) -> None:
    kab, _, depot = _seed_uav_scenario(db_session, wind_speed=16.0)

    create_resp = client.post(
        "/api/v1/uav/missions",
        json={"incident_id": kab.id, "depot_id": depot.depot_id},
    )
    assert create_resp.status_code == 200
    mission = create_resp.json()
    assert mission["feasibility_status"] in ("GO", "PARTIAL")
    assert mission["status"] == "PLANNED"
    mid = mission["id"]

    start_resp = client.post(f"/api/v1/uav/missions/{mid}/start")
    assert start_resp.status_code == 200
    assert start_resp.json()["status"] == "ACTIVE"

    tick_resp = client.post(f"/api/v1/uav/missions/{mid}/tick", json={"sim_seconds": 300.0})
    assert tick_resp.status_code == 200
    ticked = tick_resp.json()
    assert ticked["current_battery_pct"] < 100.0
    assert len(ticked["trail"]) >= 2

    abort_resp = client.post(f"/api/v1/uav/missions/{mid}/abort")
    assert abort_resp.status_code == 200
    assert abort_resp.json()["status"] == "RETURNING"
    assert abort_resp.json()["current_phase"] == "RTB"
