from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from shapely.geometry import Polygon
from sqlalchemy.orm import Session

from app.engines.alerts import evaluate_alerts
from app.models import Geofence, Incident, ThreatAssessment


def _seed_alert_scenario(db: Session) -> tuple[Incident, Geofence, Geofence]:
    t0 = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
    fp = Polygon([(4.19, 36.59), (4.21, 36.59), (4.21, 36.61), (4.19, 36.61), (4.19, 36.59)])
    inc = Incident(
        incident_code="INC-ALR-01",
        name="Kabylie Alert Test",
        status="ACTIVE",
        severity="MEDIUM",
        boundary_status="estimated",
        centroid_lat=36.60,
        centroid_lon=4.20,
        footprint_geom=fp,
        area_km2=4.0,
        detection_count=10,
        total_frp_mw=200.0,
        max_frp_mw=40.0,
        first_seen=t0 - timedelta(hours=1),
        last_seen=t0,
    )
    gf1 = Geofence(
        zone_id="GF_1",
        name="Reserve 1",
        category="forest",
        priority="HIGH",
        priority_rank=2,
        geom=Polygon([(4.26, 36.58), (4.30, 36.58), (4.30, 36.62), (4.26, 36.62), (4.26, 36.58)]),
        raw_payload={},
    )
    gf2 = Geofence(
        zone_id="GF_2",
        name="Village 2",
        category="settlement",
        priority="CRITICAL",
        priority_rank=1,
        geom=Polygon([(4.32, 36.58), (4.36, 36.58), (4.36, 36.62), (4.32, 36.62), (4.32, 36.58)]),
        raw_payload={},
    )
    db.add_all([inc, gf1, gf2])
    db.flush()

    db.add(
        ThreatAssessment(
            incident_id=inc.id,
            geofence_id=gf1.id,
            zone_id=gf1.zone_id,
            zone_name=gf1.name,
            priority=gf1.priority,
            priority_rank=gf1.priority_rank,
            intersects_now=False,
            intersects_1h=False,
            intersects_3h=True,
            intersects_6h=True,
            distance_km=4.5,
            eti_hours=2.2,
            downwind_bearing_deg=90.0,
            spread_rate_kmh=2.0,
        )
    )
    db.commit()
    return inc, gf1, gf2


def test_phase4_replayable_dedup_escalation_and_new_geofence(
    client: TestClient, db_session: Session
) -> None:
    inc, _, gf2 = _seed_alert_scenario(db_session)
    t0 = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)

    # 1. t0 -> NEW_THREAT + GEOFENCE_THREAT(GF_1) sent immediately
    step1 = evaluate_alerts(db_session, now=t0, incident_id=inc.id)
    sent1 = [a for a in step1 if a.status == "SENT"]
    assert {a.alert_type for a in sent1} == {"NEW_THREAT", "GEOFENCE_THREAT"}

    # 2. t0 + 5min (unchanged, within 30min cooldown) -> 0 SENT, suppressed logged
    step2 = evaluate_alerts(db_session, now=t0 + timedelta(minutes=5), incident_id=inc.id)
    sent2 = [a for a in step2 if a.status == "SENT"]
    suppressed2 = [a for a in step2 if a.status == "SUPPRESSED"]
    assert len(sent2) == 0
    assert len(suppressed2) >= 2

    # 3. t0 + 10min -> fire grows +40% area => ESCALATION sent immediately
    inc.area_km2 = 5.6
    inc.total_frp_mw = 280.0
    db_session.commit()

    step3 = evaluate_alerts(db_session, now=t0 + timedelta(minutes=10), incident_id=inc.id)
    sent3 = [a for a in step3 if a.status == "SENT"]
    assert len(sent3) == 1
    assert sent3[0].alert_type == "ESCALATION"

    # 4. t0 + 15min -> new geofence GF_2 threatened => GEOFENCE_THREAT(GF_2) sent immediately
    db_session.add(
        ThreatAssessment(
            incident_id=inc.id,
            geofence_id=gf2.id,
            zone_id=gf2.zone_id,
            zone_name=gf2.name,
            priority=gf2.priority,
            priority_rank=gf2.priority_rank,
            intersects_now=False,
            intersects_1h=False,
            intersects_3h=False,
            intersects_6h=True,
            distance_km=9.0,
            eti_hours=4.5,
            downwind_bearing_deg=90.0,
            spread_rate_kmh=2.0,
        )
    )
    db_session.commit()

    step4 = evaluate_alerts(db_session, now=t0 + timedelta(minutes=15), incident_id=inc.id)
    sent4 = [a for a in step4 if a.status == "SENT"]
    assert len(sent4) == 1
    assert sent4[0].alert_type == "GEOFENCE_THREAT"
    assert sent4[0].zone_id == "GF_2"

    # Verify /alerts and /alerts/stats endpoints
    alerts_resp = client.get("/api/v1/alerts", params={"status": "SENT"})
    assert alerts_resp.status_code == 200
    assert len(alerts_resp.json()) == 4

    stats_resp = client.get("/api/v1/alerts/stats")
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["sent"] == 4
    assert stats["suppressed"] >= 4
    assert stats["suppression_rate_pct"] > 0
