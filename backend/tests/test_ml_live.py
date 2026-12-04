from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import Point

from app.clustering.algorithm import Parameters
from app.core.config import settings
from app.main import app
from app.ml.features import EnvironmentFeatures, Member, extract_thermal
from app.ml.history.records import Reference
from app.ml.live.store import LiveStore, updates


def members(start=0, lon=4):
    return [
        Member(
            i,
            str(i),
            lon,
            36,
            datetime(2016, 8, 1, tzinfo=UTC) + timedelta(minutes=i),
            10,
        )
        for i in range(start, start + 5)
    ]


def test_provisional_replay_close_late_and_api(tmp_path, monkeypatch):
    monkeypatch.setattr(settings(), "report_dir", tmp_path)
    path = tmp_path / "live" / "state.sqlite"
    ref = Reference(
        "fpa",
        "1",
        date(2016, 8, 1),
        date(2016, 8, 2),
        Point(4, 36),
        "wildfire_associated",
        "DZ",
    )
    store = LiveStore(path, references=[ref], reference_version="fixture")
    points = members()
    try:
        timing = store.apply(points)
        assert len(timing["feature_ms"]) == 1 and timing["inference_ms"] == []
        alert = updates(path, 0, 100)[0]
        assert (
            alert["features"]
            == extract_thermal(points).model_dump() | EnvironmentFeatures().model_dump()
        )
        assert alert["stage"] == "provisional" and alert["probabilities"] is None
        assert alert["prototype"]["reference_status"] == "reference match"
        assert alert["prototype"]["reference_confidence"] == "weak"
        assert alert["prototype"]["score"] == 40 * 5 / 25 + 30 + 30 * 4 / 60
        assert store.apply(points)["duplicates"] == 5
        assert len(updates(path, 0, 100)) == 1
        with pytest.raises(ValueError, match="Conflicting"):
            store.apply([replace(points[0], frp=100)])
        assert len(updates(path, 0, 100)) == 1
        store.apply([], advance_to=points[-1].time + timedelta(hours=2))
        closed = updates(path, 1, 100)[0]
        assert closed["stage"] == "closed"
        assert closed["features"] == alert["features"]
        assert store.apply([replace(points[0], detection_id="late")])["late"] == 1
        client = TestClient(app)
        response = client.get("/api/v1/live/alerts?after=1").json()
        assert len(response["items"]) == 1 and response["next_cursor"] == 2
        assert client.get("/api/v1/live/alerts?after=-1").status_code == 422
    finally:
        store.db.close()
    restarted = LiveStore(path, references=[ref], reference_version="fixture")
    assert restarted.apply(points)["duplicates"] == 5
    restarted.db.close()


def test_merge_affected_only_and_transaction_rollback(tmp_path):
    path = tmp_path / "state.sqlite"
    store = LiveStore(path, params=Parameters(min_samples=2))
    t = datetime(2016, 8, 1, tzinfo=UTC)

    def at(i, lon):
        return Member(i, str(i), lon, 36, t, 10)

    try:
        store.apply([at(0, 4), at(1, 4), at(2, 4.03), at(3, 4.03), at(4, 8), at(5, 8)])
        assert len(updates(path, 0, 100)) == 3
        timing = store.apply([at(6, 4.015)])
        events = updates(path, 3, 100)
        assert len(events) == 2 and len(timing["feature_ms"]) == 1
        assert events[0]["stage"] == "merged"
        assert events[1]["features"]["detection_count"] == 5
        assert events[1]["prototype"]["reference_status"] == "no verified match"
        with pytest.raises(ValueError):
            store.apply([at(7, 4), replace(at(8, 4), lat=91)])
        assert store.db.execute("SELECT count(*) FROM members").fetchone()[0] == 7
    finally:
        store.db.close()
