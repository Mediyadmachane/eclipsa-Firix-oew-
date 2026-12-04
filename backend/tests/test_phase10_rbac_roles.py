from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from shapely.geometry import Point, Polygon
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app.models import Incident, UavDepot


def _seed_incident(db: Session, code: str = "INC-RBAC-1") -> Incident:
    poly = Polygon(
        [(4.2, 36.64), (4.24, 36.64), (4.24, 36.68), (4.2, 36.68), (4.2, 36.64)]
    )
    now = datetime.now(UTC)
    inc = Incident(
        incident_code=code,
        name="Kabylie Forest Fire",
        status="ACTIVE",
        severity="CRITICAL",
        boundary_status="estimated",
        centroid_lat=36.66,
        centroid_lon=4.22,
        footprint_geom=poly,
        area_km2=3.4,
        detection_count=8,
        total_frp_mw=210.0,
        max_frp_mw=80.0,
        first_seen=now,
        last_seen=now,
        lifecycle_state="CONFIRMED",
    )
    db.add(inc)
    db.commit()
    db.refresh(inc)
    return inc


def test_public_registration_is_citizen_only_and_rbac_enforced(
    anon_client: TestClient, client: TestClient, db_session: Session
) -> None:
    inc = _seed_incident(db_session)

    # 1. Unauthenticated caller gets 401 on protected routes (except /health)
    assert anon_client.get("/api/v1/health").status_code == 200
    assert anon_client.get("/api/v1/incidents").status_code == 401
    assert anon_client.get("/api/v1/uav/missions").status_code == 401
    assert anon_client.get("/api/v1/public/warnings").status_code == 401

    # 2. Citizen registration works and ignores/cannot elevate to ADMIN
    reg = anon_client.post(
        "/api/v1/auth/register",
        json={
            "email": "citizen1@example.com",
            "full_name": "Yasmine Citizen",
            "password": "Password123!",
            "preferred_region": "Tizi Ouzou",
        },
    )
    assert reg.status_code == 201
    c_data = reg.json()
    assert c_data["user"]["role"] == "CITIZEN"
    c_headers = {"Authorization": f"Bearer {c_data['access_token']}"}

    # 3. Citizen is strictly blocked (403) from raw detections, incidents, UAV, and admin endpoints
    assert anon_client.get("/api/v1/detections", headers=c_headers).status_code == 403
    assert anon_client.get(f"/api/v1/incidents/{inc.id}", headers=c_headers).status_code == 403
    assert anon_client.get("/api/v1/uav/missions", headers=c_headers).status_code == 403
    assert anon_client.get("/api/v1/admin/users", headers=c_headers).status_code == 403
    assert anon_client.get("/api/v1/interventions/mine", headers=c_headers).status_code == 403

    # 4. Admin creates an Emergency Team member assigned to TEAM-TIZI-01
    teams = client.get("/api/v1/teams").json()
    assert len(teams) >= 1
    team_id = teams[0]["id"]

    t_user = client.post(
        "/api/v1/admin/users",
        json={
            "email": "ahmed@rescue.oew",
            "full_name": "Ahmed Rescue",
            "password": "Password123!",
            "role": "EMERGENCY_TEAM",
            "team_id": team_id,
            "is_leader": True,
        },
    )
    assert t_user.status_code == 201
    assert t_user.json()["team_id"] == team_id
    assert t_user.json()["is_leader"] is True

    login_team = anon_client.post(
        "/api/v1/auth/login",
        json={"email": "ahmed@rescue.oew", "password": "Password123!"},
    )
    assert login_team.status_code == 200
    t_headers = {"Authorization": f"Bearer {login_team.json()['access_token']}"}

    # 5. Emergency Team sees hazard incidents + sanitized drone alerts, but is 403 on UAV/Admin
    assert anon_client.get("/api/v1/incidents", headers=t_headers).status_code == 200
    assert anon_client.get("/api/v1/team/drone-alerts", headers=t_headers).status_code == 200
    assert anon_client.get("/api/v1/uav/missions", headers=t_headers).status_code == 403
    assert anon_client.get("/api/v1/depots", headers=t_headers).status_code == 403
    assert anon_client.get("/api/v1/admin/audit-logs", headers=t_headers).status_code == 403


def test_interventions_requests_and_public_warnings_workflow(
    anon_client: TestClient, client: TestClient, db_session: Session
) -> None:
    inc = _seed_incident(db_session, "INC-RBAC-2")
    teams = client.get("/api/v1/teams").json()
    team_id = teams[0]["id"]

    client.post(
        "/api/v1/admin/users",
        json={
            "email": "sarah@rescue.oew",
            "full_name": "Sarah Leader",
            "password": "Password123!",
            "role": "EMERGENCY_TEAM",
            "team_id": team_id,
            "is_leader": True,
        },
    )
    t_tok = anon_client.post(
        "/api/v1/auth/login", json={"email": "sarah@rescue.oew", "password": "Password123!"}
    ).json()["access_token"]
    t_hdr = {"Authorization": f"Bearer {t_tok}"}

    c_tok = anon_client.post(
        "/api/v1/auth/register",
        json={"email": "cit2@example.com", "full_name": "Karim", "password": "Password123!"},
    ).json()["access_token"]
    c_hdr = {"Authorization": f"Bearer {c_tok}"}

    # Voluntary request -> Admin approve -> Team updates status -> Field report
    req = anon_client.post(
        "/api/v1/intervention-requests",
        json={"incident_id": inc.id, "message": "Ready to deploy unit 1"},
        headers=t_hdr,
    )
    assert req.status_code == 201
    req_id = req.json()["id"]

    app_res = client.patch(
        f"/api/v1/intervention-requests/{req_id}/approve",
        json={"review_note": "Approved by command"},
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "APPROVED"

    mine = anon_client.get("/api/v1/interventions/mine", headers=t_hdr).json()
    assert len(mine) == 1
    iv_id = mine[0]["id"]

    upd = anon_client.patch(
        f"/api/v1/interventions/{iv_id}/status",
        json={"status": "EN_ROUTE", "comment": "Departed station"},
        headers=t_hdr,
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "EN_ROUTE"

    rep = anon_client.post(
        f"/api/v1/interventions/{iv_id}/reports",
        json={"category": "SMOKE_PLUME", "description": "Dense smoke advancing NE"},
        headers=t_hdr,
    )
    assert rep.status_code == 201

    # Draft public warning stays hidden until Admin publishes
    w = client.post(
        "/api/v1/admin/public-warnings",
        json={
            "incident_id": inc.id,
            "title": "Wildfire Warning — Kabylie Ridge",
            "area_summary": "Ait Bouaddou Sector",
            "severity": "HIGH",
            "public_message": "Active fire detected in nearby forest ridge.",
            "safety_instructions": "Follow civil protection guidance and avoid forest roads.",
        },
    ).json()
    assert anon_client.get("/api/v1/public/warnings", headers=c_hdr).json() == []

    client.post(f"/api/v1/admin/public-warnings/{w['id']}/publish")
    pub_list = anon_client.get("/api/v1/public/warnings", headers=c_hdr).json()
    assert len(pub_list) == 1
    assert pub_list[0]["title"] == "Wildfire Warning — Kabylie Ridge"
    assert len(anon_client.get("/api/v1/public/danger-zones", headers=c_hdr).json()) == 1

    # Citizen submits observation -> visible under citizen's own reports only
    cre = anon_client.post(
        "/api/v1/public/reports",
        json={"category": "SMOKE", "note": "Smoke visible from main road"},
        headers=c_hdr,
    )
    assert cre.status_code == 201
    assert len(anon_client.get("/api/v1/public/reports/mine", headers=c_hdr).json()) == 1

    # Admin sees stats & audit logs
    assert client.get("/api/v1/admin/stats").json()["published_warnings"] == 1
    assert len(client.get("/api/v1/admin/audit-logs").json()) >= 5


def test_public_cookie_location_and_search_area_alerts(
    anon_client: TestClient, client: TestClient, db_session: Session
) -> None:
    inc = _seed_incident(db_session, code="INC-COOKIE-1")
    reg = anon_client.post(
        "/api/v1/auth/register",
        json={
            "email": "cookie_citizen@example.com",
            "full_name": "Samir Cookie",
            "password": "Password123!",
        },
    )
    assert reg.status_code == 201
    c_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Draft warning near (36.66, 4.22) must NOT appear before publish
    w = client.post(
        "/api/v1/admin/public-warnings",
        json={
            "incident_id": inc.id,
            "title": "High Wildfire Risk — Tizi Ouzou Uplands",
            "area_summary": "Tizi Ouzou Sector",
            "severity": "CRITICAL",
            "public_message": "Stay clear of forested ridges near Kabylie.",
            "safety_instructions": "Avoid trails and monitor civil protection.",
        },
    ).json()

    # Save device location cookie near Kabylie + search area cookie for "Tizi Ouzou"
    save_res = anon_client.post(
        "/api/v1/public/alert-cookies",
        json={
            "device_lat": 36.71,
            "device_lon": 4.05,
            "device_radius_km": 40.0,
            "device_source": "GPS",
            "search_label": "Tizi Ouzou",
            "search_radius_km": 50.0,
        },
        headers=c_hdr,
    )
    assert save_res.status_code == 200
    assert "oew_device_location" in save_res.cookies
    assert "oew_search_area" in save_res.cookies

    # Draft warning stays filtered out
    before = anon_client.get(
        "/api/v1/public/matched-alerts", headers=c_hdr, cookies=save_res.cookies
    )
    assert before.status_code == 200
    assert before.json()["total_published_warnings"] == 0
    assert before.json()["device_alerts"] == []
    assert before.json()["search_area_alerts"] == []

    # Publish warning -> matches BOTH device location cookie (~16 km) and search area cookie
    client.post(f"/api/v1/admin/public-warnings/{w['id']}/publish")
    matched = anon_client.get(
        "/api/v1/public/matched-alerts", headers=c_hdr, cookies=save_res.cookies
    ).json()
    assert matched["total_published_warnings"] == 1
    assert len(matched["device_alerts"]) == 1
    assert matched["device_alerts"][0]["distance_km"] < 25.0
    assert len(matched["search_area_alerts"]) == 1
    assert matched["search_area_alerts"][0]["warning"]["id"] == w["id"]

    # Clearing cookies stops cookie-based matches
    clr = anon_client.delete("/api/v1/public/alert-cookies?scope=all", headers=c_hdr)
    assert clr.status_code == 200


def test_situation_report_and_realtime_auth(
    anon_client: TestClient, client: TestClient, db_session: Session
) -> None:
    inc = _seed_incident(db_session, code="INC-SITREP-1")
    reg = anon_client.post(
        "/api/v1/auth/register",
        json={
            "email": "sitrep_citizen@example.com",
            "full_name": "Nadia Citizen",
            "password": "Password123!",
        },
    )
    c_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # SSE rejects invalid token
    assert anon_client.get("/api/v1/events/stream?token=invalid").status_code == 401
    # Citizen blocked from admin situation report and live operational wind endpoint
    assert (
        anon_client.get(
            f"/api/v1/admin/incidents/{inc.id}/situation-report", headers=c_hdr
        ).status_code
        == 403
    )
    assert (
        anon_client.get("/api/v1/weather/live?lat=36.7&lon=4.2", headers=c_hdr).status_code
        == 403
    )

    # Admin gets structured situation report
    rep = client.get(f"/api/v1/admin/incidents/{inc.id}/situation-report")
    assert rep.status_code == 200
    body = rep.json()
    assert body["incident"]["incident_code"] == "INC-SITREP-1"
    assert isinstance(body["spread_projections_estimated"], list)

    # UAV WebSocket accepts ?token= for ADMIN (not HTTPBearer blocked) and rejects CITIZEN
    depot = UavDepot(
        depot_id="DEPOT-TIZI",
        name="Tizi Test Airfield",
        latitude=36.7118,
        longitude=4.0459,
        geom=Point(4.0459, 36.7118),
        uav_model="SIM-UAV",
        max_battery_min=55.0,
        cruise_airspeed_kmh=65.0,
        sensor_swath_m=500.0,
        max_safe_wind_kmh=42.0,
        mandatory_rtb_reserve_pct=20.0,
    )
    db_session.add(depot)
    db_session.commit()
    m_res = client.post(
        "/api/v1/uav/missions",
        json={"incident_id": inc.id, "depot_id": "DEPOT-TIZI"},
    )
    assert m_res.status_code == 200
    mid = m_res.json()["id"]
    client.post(f"/api/v1/uav/missions/{mid}/start")

    admin_tok = client.headers["Authorization"].split(" ", 1)[1]
    c_tok = reg.json()["access_token"]
    try:
        with anon_client.websocket_connect(f"/api/v1/uav/missions/{mid}/ws?token={c_tok}") as ws:
            ws.receive_json()
        raise AssertionError("Citizen must not connect to UAV WebSocket")
    except WebSocketDisconnect as exc:
        assert exc.code == 1008

    with anon_client.websocket_connect(f"/api/v1/uav/missions/{mid}/ws?token={admin_tok}") as ws:
        frame = ws.receive_json()
        assert frame["mission_id"] == mid
        assert frame["simulated"] is True
