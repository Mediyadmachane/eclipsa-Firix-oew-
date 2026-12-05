from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from shapely.geometry import Point, Polygon
from sqlalchemy.orm import Session

from app.models import (
    AlertLog,
    CitizenReport,
    EmergencyTeam,
    Incident,
    Notification,
    ThermalDetection,
    UavDepot,
    UavMission,
)


def _seed_team_incident(db: Session) -> Incident:
    poly = Polygon(
        [(4.2, 36.64), (4.24, 36.64), (4.24, 36.68), (4.2, 36.68), (4.2, 36.64)]
    )
    now = datetime.now(UTC)
    inc = Incident(
        incident_code="INC-TEAM-1",
        name="Tizi Ouzou Ridge Wildfire",
        status="ACTIVE",
        severity="CRITICAL",
        boundary_status="estimated",
        centroid_lat=36.66,
        centroid_lon=4.22,
        footprint_geom=poly,
        area_km2=2.8,
        detection_count=3,
        total_frp_mw=155.0,
        max_frp_mw=75.0,
        first_seen=now,
        last_seen=now,
        lifecycle_state="CONFIRMED",
    )
    db.add(inc)
    db.flush()

    from shapely.geometry import Point

    for idx in range(3):
        db.add(
            ThermalDetection(
                detection_id=f"DET-TM-{idx}",
                source="firms_offline",
                latitude=36.66 + idx * 0.002,
                longitude=4.22 + idx * 0.002,
                geom=Point(4.22 + idx * 0.002, 36.66 + idx * 0.002),
                acq_time=now,
                acq_time_raw=now.isoformat(),
                frp_mw=40.0 + idx * 15.0,
                confidence_level="high",
                satellite="VIIRS_NOAA20",
                classification="WILDFIRE_CANDIDATE",
                incident_id=inc.id,
            )
        )
    db.add(
        CitizenReport(
            incident_id=inc.id,
            category="SMOKE_PLUME",
            confirms_fire=True,
            note="Unreviewed report should stay hidden from team detail",
            review_status="PENDING",
        )
    )
    db.add(
        CitizenReport(
            incident_id=inc.id,
            category="FLAME_SIGHTING",
            confirms_fire=True,
            note="Reviewed fire sighting on north slope",
            review_status="REVIEWED",
        )
    )
    db.add(
        AlertLog(
            incident_id=inc.id,
            incident_code=inc.incident_code,
            alert_type="UAV_DISPATCH",
            severity="CRITICAL",
            status="SENT",
            suppressed_count=2,
            acknowledged=False,
            fingerprint="fp-uav-1",
            message="[SIMULATED] UAV MSN-X dispatched from DEPOT-TIZI to inspect INC-TEAM-1.",
            details={"simulated": True},
        )
    )
    db.add(
        Notification(
            target_role="EMERGENCY_TEAM",
            incident_id=inc.id,
            category="ASSIGNMENT",
            title="Test Team Notification",
            message="New dispatch summary",
            severity="HIGH",
            is_read=False,
        )
    )
    db.commit()
    db.refresh(inc)
    return inc


def test_rescue_team_scoping_leader_rbac_and_data_isolation(
    anon_client: TestClient, client: TestClient, db_session: Session
) -> None:
    inc = _seed_team_incident(db_session)
    teams = client.get("/api/v1/teams").json()
    team1_id = teams[0]["id"]
    team2_id = teams[1]["id"]

    # Simulate legacy team status='CONTAINED' -> backend must sanitize it away
    tm1 = db_session.get(EmergencyTeam, team1_id)
    assert tm1 is not None
    tm1.status = "CONTAINED"
    db_session.commit()

    # Provision Leader and Regular Member on Team 1, plus Leader on Team 2
    for email, name, tid, leader in [
        ("leader1@rescue.oew", "Leader One", team1_id, True),
        ("member1@rescue.oew", "Member One", team1_id, False),
        ("leader2@rescue.oew", "Leader Two", team2_id, True),
    ]:
        r = client.post(
            "/api/v1/admin/users",
            json={
                "email": email,
                "full_name": name,
                "password": "Password123!",
                "role": "EMERGENCY_TEAM",
                "team_id": tid,
                "is_leader": leader,
            },
        )
        assert r.status_code == 201

    def login_headers(email: str) -> dict[str, str]:
        resp = anon_client.post(
            "/api/v1/auth/login", json={"email": email, "password": "Password123!"}
        )
        assert resp.status_code == 200
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    h_leader1 = login_headers("leader1@rescue.oew")
    h_member1 = login_headers("member1@rescue.oew")
    h_leader2 = login_headers("leader2@rescue.oew")

    # 1. Team overview fixes CONTAINED -> AVAILABLE
    ov = anon_client.get("/api/v1/team/overview", headers=h_leader1).json()
    assert ov["availability_status"] != "CONTAINED"
    assert ov["availability_status"] == "AVAILABLE"
    assert ov["total_members"] == 2

    # 2. Only leader can update availability
    assert (
        anon_client.patch(
            "/api/v1/team/availability",
            headers=h_member1,
            json={"availability_status": "STANDBY"},
        ).status_code
        == 403
    )
    ok_av = anon_client.patch(
        "/api/v1/team/availability",
        headers=h_leader1,
        json={"availability_status": "STANDBY"},
    )
    assert ok_av.status_code == 200
    assert ok_av.json()["availability_status"] == "STANDBY"

    # 3. Assign Team 1 to incident and verify Team 2 does NOT count Team 1's incidents/reports
    iv_res = client.post(
        "/api/v1/interventions",
        json={"incident_id": inc.id, "team_id": team1_id, "notes": "Dispatch Team 1"},
    )
    assert iv_res.status_code == 201
    iv_id = iv_res.json()["id"]

    dash1 = anon_client.get("/api/v1/team/dashboard?period=all", headers=h_leader1).json()
    dash2 = anon_client.get("/api/v1/team/dashboard?period=all", headers=h_leader2).json()
    assert dash1["kpis"]["assigned_incidents_count"] == 1
    assert dash1["kpis"]["critical_assigned_incidents_count"] == 1
    assert len(dash1["thermal_activity"]["series"]) == 1
    assert dash2["kpis"]["assigned_incidents_count"] == 0

    # 4. Members list is strictly team-scoped
    mems1 = anon_client.get("/api/v1/team/members", headers=h_member1).json()
    assert {m["email"] for m in mems1} == {"leader1@rescue.oew", "member1@rescue.oew"}

    # 5. Incident detail omits unreviewed citizen reports and omits depot names in UAV recon
    detail = anon_client.get(f"/api/v1/team/incidents/{inc.id}/detail", headers=h_member1).json()
    assert len(detail["reviewed_citizen_reports"]) == 1
    assert detail["reviewed_citizen_reports"][0]["review_status"] == "REVIEWED"
    assert len(detail["thermal"]["observations"]) == 3

    drone_alerts = anon_client.get("/api/v1/team/drone-alerts", headers=h_member1).json()
    assert len(drone_alerts) == 1
    assert "DEPOT-TIZI" not in drone_alerts[0]["message"]
    assert drone_alerts[0]["suppressed_count"] == 2

    # 6. Duplicate coordination request prevention & cancellation
    req1 = anon_client.post(
        "/api/v1/intervention-requests",
        headers=h_leader2,
        json={"incident_id": inc.id, "message": "Unit 2 standby"},
    )
    assert req1.status_code == 201
    req_dup = anon_client.post(
        "/api/v1/intervention-requests",
        headers=h_leader2,
        json={"incident_id": inc.id, "message": "Duplicate"},
    )
    assert req_dup.status_code == 409
    cancel = anon_client.patch(
        f"/api/v1/intervention-requests/{req1.json()['id']}/cancel", headers=h_leader2
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELLED"

    # 7. Field reports draft -> submit -> leader review; cross-team review blocked
    rep = anon_client.post(
        f"/api/v1/interventions/{iv_id}/reports",
        headers=h_member1,
        json={
            "title": "Perimeter Spot Check",
            "category": "INCIDENT_UPDATE",
            "description": "Smoke rising near ridge road",
            "save_as_draft": True,
        },
    )
    assert rep.status_code == 201
    rep_id = rep.json()["id"]
    assert rep.json()["review_status"] == "DRAFT"

    # Submit draft
    sub = anon_client.patch(
        f"/api/v1/field-reports/{rep_id}", headers=h_member1, json={"submit": True}
    )
    assert sub.status_code == 200
    assert sub.json()["review_status"] == "PENDING"

    # Regular member cannot review; Leader 2 cannot access Team 1 report; Leader 1 can review
    assert (
        anon_client.patch(
            f"/api/v1/field-reports/{rep_id}",
            headers=h_member1,
            json={"review_status": "REVIEWED"},
        ).status_code
        == 403
    )
    assert (
        anon_client.patch(
            f"/api/v1/field-reports/{rep_id}",
            headers=h_leader2,
            json={"review_status": "REVIEWED"},
        ).status_code
        == 403
    )
    rev = anon_client.patch(
        f"/api/v1/field-reports/{rep_id}",
        headers=h_leader1,
        json={"review_status": "REVIEWED", "admin_feedback": "Verified by team leader"},
    )
    assert rev.status_code == 200
    assert rev.json()["review_status"] == "REVIEWED"

    # 8. Mark-all-read updates notifications without auto-acknowledging AlertLog
    mk = anon_client.patch("/api/v1/notifications/read-all", headers=h_member1)
    assert mk.status_code == 200
    assert mk.json()["marked_read"] >= 1
    alerts_after = anon_client.get("/api/v1/alerts", headers=h_member1).json()
    assert alerts_after[0]["acknowledged"] is False

    # 9. Team incident detail works safely when UavMission rows exist (sanitized disclaimer)
    depot = UavDepot(
        depot_id="DEPOT-TEST-TEAM",
        name="Test Depot",
        latitude=36.70,
        longitude=4.05,
        geom=Point(4.05, 36.70),
        uav_model="Atlas-Recon-X1",
        max_battery_min=55.0,
        cruise_airspeed_kmh=65.0,
        sensor_swath_m=450.0,
        max_safe_wind_kmh=42.0,
        mandatory_rtb_reserve_pct=20.0,
        raw_payload={},
    )
    db_session.add(depot)
    db_session.flush()
    db_session.add(
        UavMission(
            mission_code="MSN-TEAM-SANITIZED",
            incident_id=inc.id,
            depot_id=depot.id,
            depot_code=depot.depot_id,
            status="COMPLETED",
            feasibility_status="GO",
            coverage_type="FULL",
            reasons=[],
            waypoints=[[36.70, 4.05], [36.66, 4.22]],
            planned_distance_km=12.0,
            planned_duration_min=15.0,
            estimated_battery_used_pct=25.0,
            planned_coverage_pct=100.0,
            current_lat=36.70,
            current_lon=4.05,
            achieved_coverage_pct=100.0,
        )
    )
    db_session.commit()

    detail = anon_client.get(f"/api/v1/team/incidents/{inc.id}/detail", headers=h_member1)
    assert detail.status_code == 200
    sims = detail.json()["sanitized_uav_recon"]["simulations"]
    assert len(sims) == 1
    assert "SIMULATED" in sims[0]["simulation_disclaimer"]
    assert "waypoints" not in sims[0]
    assert "depot_code" not in sims[0]
