from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from shapely.geometry import Point, Polygon
from sqlalchemy.orm import Session

from app.engines.fire.evidence import compute_evidence_breakdown
from app.models import HeatSource, Incident, ThermalDetection, UavDepot


def _seed_basic_incident(db: Session, code: str = "INC-P9-01") -> Incident:
    poly = Polygon(
        [
            (4.20, 36.64),
            (4.24, 36.64),
            (4.24, 36.68),
            (4.20, 36.68),
            (4.20, 36.64),
        ]
    )
    now = datetime.now(UTC)
    inc = Incident(
        incident_code=code,
        name="Kabylie Ridge Wildfire",
        status="ACTIVE",
        severity="HIGH",
        boundary_status="estimated",
        centroid_lat=36.66,
        centroid_lon=4.22,
        footprint_geom=poly,
        area_km2=4.2,
        detection_count=4,
        total_frp_mw=140.0,
        max_frp_mw=68.0,
        first_seen=now - timedelta(hours=1),
        last_seen=now,
        lifecycle_state="DETECTED",
        evidence_breakdown=compute_evidence_breakdown(
            centroid_lat=36.66,
            centroid_lon=4.22,
            detection_count=4,
            max_frp_mw=68.0,
            last_seen=now,
            now=now,
        ),
    )
    db.add(inc)
    db.commit()
    db.refresh(inc)
    return inc


def test_evidence_breakdown_and_industrial_context(db_session: Session) -> None:
    now = datetime.now(UTC)
    hs = HeatSource(
        source_key="HS-PLANT-1",
        centroid_lat=36.66,
        centroid_lon=4.22,
        geom=Point(4.22, 36.66),
        detection_count=15,
        distinct_days=10,
        distinct_passes=15,
        mean_frp_mw=18.0,
        frp_cv=0.12,
        first_seen=now - timedelta(days=10),
        last_seen=now,
        reasons=["persistent_day_span"],
    )
    det_normal = ThermalDetection(
        detection_id="D-NORM-1",
        source="firms_offline",
        latitude=36.661,
        longitude=4.221,
        geom=Point(4.221, 36.661),
        acq_time=now,
        acq_time_raw=now.isoformat(),
        frp_mw=20.0,
        confidence_level="HIGH",
        confidence_pct=88.0,
    )
    ev_normal = compute_evidence_breakdown(
        centroid_lat=36.661,
        centroid_lon=4.221,
        detections=[det_normal],
        heat_sources=[hs],
        now=now,
    )
    assert ev_normal["industrial_context"] == "POSSIBLE_NORMAL_INDUSTRIAL_HEAT"
    assert ev_normal["history_penalty"] >= 0.8

    det_unusual = ThermalDetection(
        detection_id="D-SPIKE-1",
        source="firms_offline",
        latitude=36.661,
        longitude=4.221,
        geom=Point(4.221, 36.661),
        acq_time=now,
        acq_time_raw=now.isoformat(),
        frp_mw=110.0,
        confidence_level="HIGH",
        confidence_pct=92.0,
    )
    ev_unusual = compute_evidence_breakdown(
        centroid_lat=36.661,
        centroid_lon=4.221,
        detections=[det_unusual],
        heat_sources=[hs],
        now=now,
    )
    assert ev_unusual["industrial_context"] == "UNUSUAL_HEAT_NEAR_INDUSTRIAL_SITE"
    assert ev_unusual["composite_score"] > ev_normal["composite_score"]


def test_incident_lifecycle_and_citizen_reports(client: TestClient, db_session: Session) -> None:
    inc = _seed_basic_incident(db_session)

    r1 = client.post(
        f"/api/v1/incidents/{inc.id}/citizen-report",
        json={"confirms_fire": True, "note": "Smoke visible from ridge"},
    )
    assert r1.status_code == 200
    assert r1.json()["citizen_yes_count"] == 1
    assert r1.json()["lifecycle_state"] == "UNDER_VERIFICATION"

    r2 = client.post(
        f"/api/v1/incidents/{inc.id}/citizen-report",
        json={"confirms_fire": True, "note": "Flames spotted"},
    )
    assert r2.status_code == 200
    assert r2.json()["citizen_yes_count"] == 2
    assert r2.json()["lifecycle_state"] == "CONFIRMED"

    r_no = client.post(
        f"/api/v1/incidents/{inc.id}/citizen-report",
        json={"confirms_fire": False},
    )
    assert r_no.status_code == 200
    assert r_no.json()["citizen_no_count"] == 1

    fa = client.post(
        f"/api/v1/incidents/{inc.id}/lifecycle",
        json={"lifecycle_state": "FALSE_ALARM"},
    )
    assert fa.status_code == 200
    assert fa.json()["lifecycle_state"] == "FALSE_ALARM"
    assert fa.json()["status"] == "FALSE_ALARM"


def test_alert_suppression_rollup_and_acknowledge(client: TestClient, db_session: Session) -> None:
    inc = _seed_basic_incident(db_session, "INC-P9-ALT")

    first = client.post(f"/api/v1/alerts/evaluate?incident_id={inc.id}")
    assert first.status_code == 200
    sent_alerts = [a for a in first.json() if a["status"] == "SENT"]
    assert len(sent_alerts) == 1
    alert_id = sent_alerts[0]["id"]
    assert sent_alerts[0]["suppressed_count"] == 0

    # Two repeat evaluations increment suppressed_count on the canonical SENT alert
    client.post(f"/api/v1/alerts/evaluate?incident_id={inc.id}")
    client.post(f"/api/v1/alerts/evaluate?incident_id={inc.id}")

    listed = client.get(f"/api/v1/alerts?incident_id={inc.id}&status=SENT").json()
    target = next(a for a in listed if a["id"] == alert_id)
    assert target["suppressed_count"] >= 2

    ack = client.post(f"/api/v1/alerts/{alert_id}/acknowledge")
    assert ack.status_code == 200
    assert ack.json()["acknowledged"] is True
    assert ack.json()["acknowledged_at"] is not None

    res = client.post(f"/api/v1/alerts/{alert_id}/resolve")
    assert res.status_code == 200
    assert res.json()["resolved"] is True


def test_independent_teams_uav_and_dashboard_summary(
    client: TestClient, db_session: Session
) -> None:
    inc = _seed_basic_incident(db_session, "INC-P9-OPS")
    depot = UavDepot(
        depot_id="DEPOT-TIZI",
        name="Tizi Ouzou Airfield",
        latitude=36.71,
        longitude=4.05,
        geom=Point(4.05, 36.71),
        uav_model="OEW-Recon-V1",
        max_battery_min=90.0,
        cruise_airspeed_kmh=72.0,
        sensor_swath_m=400.0,
        max_safe_wind_kmh=45.0,
        mandatory_rtb_reserve_pct=20.0,
        raw_payload={},
    )
    db_session.add(depot)
    db_session.commit()

    # Dispatch UAV
    msn = client.post(
        "/api/v1/uav/missions",
        json={"incident_id": inc.id, "depot_id": "DEPOT-TIZI"},
    ).json()
    start_res = client.post(f"/api/v1/uav/missions/{msn['id']}/start")
    assert start_res.status_code == 200

    # Independently dispatch ground team
    teams = client.get("/api/v1/teams").json()
    assert len(teams) >= 3
    team_id = teams[0]["id"]
    disp = client.post(f"/api/v1/teams/{team_id}/dispatch", json={"incident_id": inc.id})
    assert disp.status_code == 200
    assert disp.json()["status"] == "EN_ROUTE"
    assert disp.json()["assigned_incident_id"] == inc.id

    # Request support -> independent SUPPORT_REQUEST SENT alert alongside UAV/TEAM dispatch
    sup = client.post(
        f"/api/v1/teams/{team_id}/status",
        json={"status": "ON_SCENE", "needs_support": True},
    )
    assert sup.status_code == 200
    assert sup.json()["needs_support"] is True

    sent_types = {
        a["alert_type"]
        for a in client.get(f"/api/v1/alerts?incident_id={inc.id}&status=SENT").json()
    }
    assert {"UAV_DISPATCH", "TEAM_DISPATCH", "SUPPORT_REQUEST"}.issubset(sent_types)

    summary = client.get("/api/v1/dashboard/summary")
    assert summary.status_code == 200
    body = summary.json()
    assert body["active_incidents"] == 1
    assert body["confirmed_incidents"] == 1
    assert body["deployed_teams"] == 1
    assert body["active_drones"] == 1
    assert body["unacknowledged_critical_alerts"] >= 1


def test_team_road_route_parsing_and_reset(client: TestClient, db_session: Session, monkeypatch) -> None:
    inc = _seed_basic_incident(db_session, "INC-ROAD-1")

    class _FakeResp:
        status_code = 200

        def json(self) -> dict:
            return {
                "code": "Ok",
                "routes": [
                    {
                        "distance": 18450.0,
                        "duration": 1320.0,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [4.0497, 36.7169],
                                [4.1120, 36.7010],
                                [4.1850, 36.6820],
                                [4.2400, 36.6600],
                            ],
                        },
                        "legs": [
                            {
                                "steps": [
                                    {
                                        "name": "RN12",
                                        "distance": 9200.0,
                                        "duration": 620.0,
                                        "maneuver": {
                                            "type": "depart",
                                            "location": [4.0497, 36.7169],
                                        },
                                    },
                                    {
                                        "name": "CW147",
                                        "distance": 9250.0,
                                        "duration": 700.0,
                                        "maneuver": {
                                            "type": "turn",
                                            "modifier": "right",
                                            "location": [4.1850, 36.6820],
                                        },
                                    },
                                ]
                            }
                        ],
                    }
                ],
            }

    from app.core import routing as routing_mod

    routing_mod._ROUTE_CACHE.clear()
    monkeypatch.setenv("OEW_ENABLE_OSRM_IN_TESTS", "1")
    monkeypatch.setattr(routing_mod.httpx, "get", lambda *a, **kw: _FakeResp())

    teams = client.get("/api/v1/teams").json()
    team_id = teams[0]["id"]
    disp = client.post(f"/api/v1/teams/{team_id}/dispatch", json={"incident_id": inc.id})
    assert disp.status_code == 200
    body = disp.json()
    assert body["route_source"] == "osrm"
    assert body["route_distance_km"] == 18.45
    assert body["eta_min"] == 22.0
    assert len(body["route_coords"]) == 4
    assert body["route_coords"][0] == [36.7169, 4.0497]
    assert "Turn right on CW147" in body["route_steps"][1]["instruction"]

    route_res = client.get(f"/api/v1/teams/{team_id}/route")
    assert route_res.status_code == 200
    assert route_res.json()["source"] == "osrm"
    assert len(route_res.json()["coordinates"]) == 4

    reset = client.post(f"/api/v1/teams/{team_id}/status", json={"status": "AVAILABLE"})
    assert reset.status_code == 200
    assert reset.json()["route_coords"] is None
    assert reset.json()["route_distance_km"] is None


def test_shortest_alternative_route_and_nearest_dispatch(
    client: TestClient, db_session: Session, monkeypatch
) -> None:
    inc = _seed_basic_incident(db_session, "INC-NEAREST-1")

    class _AltResp:
        status_code = 200

        def __init__(self, start_lon: float, start_lat: float) -> None:
            self.start_lon = start_lon
            self.start_lat = start_lat

        def json(self) -> dict:
            # Near Tizi Ouzou station vs El Tarf / Bejaia
            base_dist = abs(self.start_lon - inc.centroid_lon) * 90_000.0 + 12_000.0
            return {
                "code": "Ok",
                "routes": [
                    {
                        "distance": base_dist + 45_000.0,
                        "duration": 2400.0,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[self.start_lon, self.start_lat], [4.24, 36.66]],
                        },
                        "legs": [{"steps": []}],
                    },
                    {
                        "distance": base_dist,
                        "duration": 2500.0,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [self.start_lon, self.start_lat],
                                [4.14, 36.69],
                                [4.24, 36.66],
                            ],
                        },
                        "legs": [{"steps": []}],
                    },
                ],
            }

    from app.core import routing as routing_mod

    def _fake_get(url: str, **_kw):
        seg = url.rsplit("/", 1)[-1].split(";")[0]
        lon_s, lat_s = seg.split(",")
        return _AltResp(float(lon_s), float(lat_s))

    routing_mod._ROUTE_CACHE.clear()
    monkeypatch.setenv("OEW_ENABLE_OSRM_IN_TESTS", "1")
    monkeypatch.setattr(routing_mod.httpx, "get", _fake_get)

    nearest = client.post(f"/api/v1/incidents/{inc.id}/dispatch-nearest")
    assert nearest.status_code == 200
    body = nearest.json()
    assert body["team_code"] == "TEAM-TIZI-01"
    assert body["route_source"] == "osrm"
    # Selected the 3-point shorter alternative route (~30 km) rather than +45 km highway detour
    assert len(body["route_coords"]) == 3
    assert body["route_distance_km"] < 40.0
