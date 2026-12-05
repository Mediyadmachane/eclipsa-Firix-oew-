"""Integration tests for OEW ML feature extraction, caching lifecycle, audit, live store, and RBAC."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import Point, Polygon
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.ml.features import SCHEMA_VERSION, EnvironmentFeatures, Member, extract_thermal
from app.ml.lifecycle import MLModelRegistry
from app.ml.live.store import LiveStore, updates
from app.models import (
    EonetEvent,
    Geofence,
    HeatSource,
    Incident,
    MLPrediction,
    ThermalDetection,
    User,
    WindTerrainGrid,
)


def _seed_incident_with_context(db_session: Session) -> Incident:
    base = datetime(2026, 8, 10, 12, 0, tzinfo=UTC)
    fp = Polygon([(4.15, 36.60), (4.25, 36.60), (4.25, 36.70), (4.15, 36.70)])
    inc = Incident(
        incident_code="INC-ML-1",
        name="Kabylie ML Test",
        status="ACTIVE",
        severity="HIGH",
        boundary_status="estimated",
        centroid_lat=36.65,
        centroid_lon=4.20,
        footprint_geom=fp,
        area_km2=12.4,
        detection_count=5,
        total_frp_mw=350.0,
        max_frp_mw=95.0,
        first_seen=base,
        last_seen=base + timedelta(hours=2),
        lifecycle_state="CONFIRMED",
    )
    db_session.add(inc)
    db_session.flush()

    for i in range(5):
        t = base + timedelta(minutes=30 * i)
        db_session.add(
            ThermalDetection(
                detection_id=f"ml-det-{i}",
                latitude=36.64 + i * 0.005,
                longitude=4.19 + i * 0.005,
                geom=Point(4.19 + i * 0.005, 36.64 + i * 0.005),
                acq_time=t,
                acq_time_raw=t.isoformat(),
                frp_mw=50.0 + i * 11.25,
                confidence_pct=85.0,
                confidence_level="high",
                satellite="VIIRS",
                daynight="D",
                raw_payload={},
                classification="WILDFIRE_CANDIDATE",
                incident_id=inc.id,
            )
        )

    db_session.add(
        WindTerrainGrid(
            grid_id="GRID-KAB-1",
            latitude=36.66,
            longitude=4.21,
            geom=Point(4.21, 36.66),
            timestamp=base + timedelta(hours=1),
            wind_speed_kmh=24.0,
            wind_bearing_deg=230.0,
            terrain_slope_deg=11.0,
            fuel_dryness_index=0.82,
            raw_payload={},
        )
    )
    db_session.add(
        Geofence(
            zone_id="GF-ML-1",
            name="Test Forest Reserve",
            category="Forest",
            priority="CRITICAL",
            priority_rank=1,
            geom=Polygon([(4.205, 36.65), (4.28, 36.65), (4.28, 36.71), (4.205, 36.71)]),
            raw_payload={},
        )
    )
    db_session.add(
        HeatSource(
            source_key="HS-ML-1",
            centroid_lat=36.67,
            centroid_lon=4.23,
            geom=Point(4.23, 36.67),
            detection_count=60,
            distinct_days=4,
            distinct_passes=8,
            mean_frp_mw=15.0,
            frp_cv=0.1,
            first_seen=base - timedelta(days=4),
            last_seen=base,
            reasons=["steady_frp"],
        )
    )
    db_session.add(
        EonetEvent(
            event_id="EONET-ML-1",
            title="Kabylie Wildfire",
            category="wildfires",
            event_date=base + timedelta(hours=1),
            geometry_type="Point",
            geom=Point(4.20, 36.65),
            boundary_status="verified",
            raw_payload={},
        )
    )
    db_session.commit()
    db_session.refresh(inc)
    return inc


def test_ml_endpoints_rbac_features_predict_and_audit(
    anon_client: TestClient,
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inc = _seed_incident_with_context(db_session)
    monkeypatch.setattr(get_settings(), "ML_REPORT_DIR", str(tmp_path / "ml_reports"))

    # Create Citizen & Emergency Team users for strict RBAC verification
    team_user = User(
        email="team-ml@oew.local",
        full_name="Team ML",
        password_hash=hash_password("Pass123!"),
        role="EMERGENCY_TEAM",
        is_active=True,
    )
    cit_user = User(
        email="cit-ml@oew.local",
        full_name="Cit ML",
        password_hash=hash_password("Pass123!"),
        role="CITIZEN",
        is_active=True,
    )
    db_session.add_all([team_user, cit_user])
    db_session.commit()
    db_session.refresh(team_user)
    db_session.refresh(cit_user)

    team_hdr = {
        "Authorization": f"Bearer {create_access_token(user_id=team_user.id, role='EMERGENCY_TEAM', email=team_user.email)}"
    }
    cit_hdr = {
        "Authorization": f"Bearer {create_access_token(user_id=cit_user.id, role='CITIZEN', email=cit_user.email)}"
    }

    # Unauthenticated & Citizen blocked
    assert anon_client.get("/api/v1/ml/status").status_code == 401
    assert anon_client.get("/api/v1/ml/status", headers=cit_hdr).status_code == 403
    assert (
        anon_client.get(f"/api/v1/ml/incidents/{inc.id}/features", headers=cit_hdr).status_code
        == 403
    )
    assert anon_client.get("/api/v1/live/alerts", headers=cit_hdr).status_code == 403

    # Team can query ML status & incident features, but blocked from ADMIN audit/ingest
    status_res = anon_client.get("/api/v1/ml/status", headers=team_hdr)
    assert status_res.status_code == 200
    assert status_res.json()["schema_version"] == SCHEMA_VERSION

    feat_res = anon_client.get(f"/api/v1/ml/incidents/{inc.id}/features", headers=team_hdr)
    assert feat_res.status_code == 200
    feat_body = feat_res.json()
    assert feat_body["incident_code"] == "INC-ML-1"
    assert feat_body["thermal"]["detection_count"] == 5
    assert feat_body["environment"]["wind_speed_kmh"] == 24.0
    assert feat_body["geography"]["nearest_zone_km"] == pytest.approx(0.0)
    assert feat_body["geography"]["nearest_industrial_site_km"] is not None
    assert len(feat_body["eonet_matches"]) == 1
    assert feat_body["classification"]["status"] == "not_trained"
    assert feat_body["prototype"]["score"] > 0

    assert anon_client.post("/api/v1/ml/audit", json={}, headers=team_hdr).status_code == 403

    # Admin runs predict & persists MLPrediction row
    pred_res = client.post("/api/v1/ml/predict", json={"incident_id": inc.id, "persist": True})
    assert pred_res.status_code == 200
    pred_body = pred_res.json()
    assert pred_body["prediction_id"] is not None
    assert pred_body["classification"]["status"] == "not_trained"

    history_res = client.get(f"/api/v1/ml/predictions?incident_id={inc.id}")
    assert history_res.status_code == 200
    assert len(history_res.json()) == 1
    assert history_res.json()[0]["cluster_key"] == "INC-ML-1"
    assert db_session.query(MLPrediction).count() == 1

    # Admin runs ML audit + immutable publish
    audit_res = client.post("/api/v1/ml/audit", json={"publish": True})
    assert audit_res.status_code == 200
    audit_body = audit_res.json()
    assert audit_body["clusters_audited"] == 1
    assert audit_body["readiness"]["decision"] == "blocked"
    assert Path(audit_body["published_dir"]).is_dir()


def test_ml_live_store_and_endpoint_isolation(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.ml.lifecycle import ml_registry

    ml_registry.shutdown()
    monkeypatch.setattr(get_settings(), "ML_REPORT_DIR", str(tmp_path / "ml_reports"))
    monkeypatch.setattr(
        get_settings(), "ML_LIVE_STATE_PATH", str(tmp_path / "live" / "state.sqlite")
    )

    try:
        ingest_payload = {
            "members": [
                {
                    "detection_id": f"live-d-{i}",
                    "latitude": 36.65 + i * 0.001,
                    "longitude": 4.20 + i * 0.001,
                    "acq_time": (
                        datetime(2026, 8, 10, 12, 0, tzinfo=UTC) + timedelta(minutes=i * 2)
                    ).isoformat(),
                    "frp_mw": 45.0,
                    "confidence": "high",
                    "daynight": "D",
                    "satellite": "VIIRS",
                }
                for i in range(5)
            ]
        }
        res = client.post("/api/v1/ml/live/ingest", json=ingest_payload)
        assert res.status_code == 200
        body = res.json()
        assert body["emitted_count"] >= 1
        assert body["items"][0]["incident"]["detection_count"] == 5

        alerts = client.get("/api/v1/live/alerts?after=0&limit=100")
        assert alerts.status_code == 200
        assert len(alerts.json()["items"]) == body["emitted_count"]
    finally:
        ml_registry.shutdown()


def test_cached_model_lifecycle_loads_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify MLModelRegistry caches the model instance across repeated calls without reloading."""
    import app.ml.lifecycle as lifecycle_mod

    load_calls = []

    class _FakeModel:
        version = "sha256-cached-v1"
        classes = ["wildfire_associated", "verified_non_fire"]
        stages = {"provisional", "closed"}

        def __init__(self, path: Path, allow_probe: bool = False) -> None:
            load_calls.append(path)

        def predict(self, row: dict) -> dict[str, float]:
            return {"wildfire_associated": 0.85, "verified_non_fire": 0.15}

    model_file = tmp_path / "dummy.onnx"
    model_file.write_bytes(b"onnx-bytes")
    monkeypatch.setattr(lifecycle_mod, "FrozenModel", _FakeModel)

    reg = MLModelRegistry()
    cfg = get_settings().model_copy(
        update={
            "ML_ONNX_MODEL_PATH": str(model_file),
            "ML_LIVE_STATE_PATH": str(tmp_path / "state.sqlite"),
        }
    )
    reg.initialize(cfg)
    assert len(load_calls) == 1
    m1 = reg.get_model()
    m2 = reg.get_model()
    assert m1 is m2
    assert len(load_calls) == 1
    assert reg.status()["model_version"] == "sha256-cached-v1"
    reg.shutdown()


def test_live_store_merge_and_rollback(tmp_path: Path) -> None:
    path = tmp_path / "state.sqlite"
    store = LiveStore(path)
    t = datetime(2026, 8, 1, tzinfo=UTC)
    pts = [
        Member(i, f"id-{i}", 4.0 + i * 0.001, 36.0, t + timedelta(minutes=i), 10.0)
        for i in range(5)
    ]
    try:
        timing = store.apply(pts)
        assert len(timing["feature_ms"]) == 1
        assert (
            updates(path, 0, 100)[0]["features"]
            == extract_thermal(pts).model_dump() | EnvironmentFeatures().model_dump()
        )
        with pytest.raises(ValueError):
            store.apply([Member(9, "bad", 4.0, 91.0, t, 10.0)])
        assert store.db.execute("SELECT count(*) FROM members").fetchone()[0] == 5
        store.apply([replace(pts[0])])  # duplicate ignored idempotently
    finally:
        store.db.close()
