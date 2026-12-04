from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from shapely.geometry import Point, Polygon
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.fire import classify_detections, cluster_and_build_incidents
from app.models import EonetEvent, ThermalDetection


def _seed_oracle_detections(db: Session) -> None:
    """Seed realistic multi-zone scenario ONLY in tests.

    ID prefixes (FLR, NSE, KAB, KAL, CHL) act strictly as an evaluation oracle in assertions;
    the classifier never reads detection_id.
    """
    base = datetime(2026, 11, 27, 6, 0, tzinfo=UTC)
    rows: list[ThermalDetection] = []

    # 5 stationary flare sites (FLR1..FLR5): >= 55 detections in <1km, 4 days, low FRP CV
    flare_centers = [
        (31.68, 6.07),  # Hassi Messaoud
        (32.95, 3.25),  # Hassi R'Mel
        (35.88, -0.31),  # Arzew
        (36.88, 6.95),  # Skikda
        (28.05, 9.65),  # In Amenas
    ]
    for f_idx, (clat, clon) in enumerate(flare_centers, start=1):
        for k in range(56):
            dt = base + timedelta(hours=k * 1.6)  # spans ~3.7 days
            lat = clat + ((k % 5) - 2) * 0.001
            lon = clon + (((k // 5) % 5) - 2) * 0.001
            rows.append(
                ThermalDetection(
                    detection_id=f"FLR{f_idx}_{k:04d}",
                    source="test_oracle",
                    latitude=lat,
                    longitude=lon,
                    geom=Point(lon, lat),
                    acq_time=dt,
                    acq_time_raw=dt.isoformat(),
                    frp_mw=50.0 + (k % 3) * 1.5,  # very steady CV < 0.05
                    confidence_raw="high",
                    confidence_level="high",
                    confidence_pct=None,
                    satellite="VIIRS_SNPP" if k % 2 == 0 else "NOAA-20",
                    daynight="D" if k % 2 == 0 else "N",
                    is_partial=False,
                    raw_payload={},
                )
            )

    # 12 isolated low-confidence noise detections (NSE)
    for k in range(12):
        lat = 34.0 + k * 0.15
        lon = 1.0 + k * 0.25
        dt = base + timedelta(hours=k * 7)
        rows.append(
            ThermalDetection(
                detection_id=f"NSE_{k:04d}",
                source="test_oracle",
                latitude=lat,
                longitude=lon,
                geom=Point(lon, lat),
                acq_time=dt,
                acq_time_raw=dt.isoformat(),
                frp_mw=4.5,
                confidence_raw="low",
                confidence_level="low",
                confidence_pct=None,
                satellite="MODIS",
                daynight="D",
                is_partial=False,
                raw_payload={},
            )
        )

    # 3 wildfire zones: KAB (Kabylie), KAL (El Kala), CHL (Chlef/Ouarsenis)
    # Two windows each so history snapshots show growth
    fire_zones = [
        ("KAB", 36.66, 4.28),
        ("KAL", 36.82, 8.42),
        ("CHL", 36.05, 1.38),
    ]
    for prefix, clat, clon in fire_zones:
        # Window 0: 8 detections tight
        for k in range(8):
            lat = clat + (k % 3) * 0.004
            lon = clon + (k // 3) * 0.004
            dt = base + timedelta(hours=1 + k * 0.3)
            rows.append(
                ThermalDetection(
                    detection_id=f"{prefix}_W0_{k:03d}",
                    source="test_oracle",
                    latitude=lat,
                    longitude=lon,
                    geom=Point(lon, lat),
                    acq_time=dt,
                    acq_time_raw=dt.isoformat(),
                    frp_mw=45.0 + k * 5.0,
                    confidence_raw="88",
                    confidence_level="high",
                    confidence_pct=88.0,
                    satellite="VIIRS_SNPP",
                    daynight="D",
                    is_partial=False,
                    raw_payload={},
                )
            )
        # Window 1 (6h later): 14 detections spread wider (growing)
        for k in range(14):
            lat = clat + ((k % 4) - 1) * 0.007
            lon = clon + ((k // 4) - 1) * 0.007
            dt = base + timedelta(hours=7 + k * 0.25)
            rows.append(
                ThermalDetection(
                    detection_id=f"{prefix}_W1_{k:03d}",
                    source="test_oracle",
                    latitude=lat,
                    longitude=lon,
                    geom=Point(lon, lat),
                    acq_time=dt,
                    acq_time_raw=dt.isoformat(),
                    frp_mw=80.0 + k * 6.0,
                    confidence_raw="high",
                    confidence_level="high",
                    confidence_pct=None,
                    satellite="NOAA-20",
                    daynight="D",
                    is_partial=False,
                    raw_payload={},
                )
            )

    # Matching EONET wildfire polygon near Kabylie
    eonet_kab = EonetEvent(
        event_id="EONET_KAB_1",
        title="Kabylie Wildfire",
        category="wildfires",
        event_date=base + timedelta(hours=8),
        geometry_type="Polygon",
        geom=Polygon(
            [
                (4.25, 36.63),
                (4.32, 36.63),
                (4.32, 36.70),
                (4.25, 36.70),
                (4.25, 36.63),
            ]
        ),
        boundary_status="verified",
        raw_payload={},
    )
    db.add_all(rows)
    db.add(eonet_kab)
    db.commit()


def test_phase2_oracle_precision_recall_and_incidents(
    client: TestClient, db_session: Session
) -> None:
    _seed_oracle_detections(db_session)

    summary = classify_detections(db_session)
    incidents = cluster_and_build_incidents(db_session)

    assert summary.heat_sources_found == 5
    assert len(incidents) == 3

    all_dets = db_session.execute(select(ThermalDetection)).scalars().all()
    classes = ("STATIONARY_HEAT_SOURCE", "NOISE", "WILDFIRE_CANDIDATE")

    def oracle_label(det_id: str) -> str:
        if det_id.startswith("FLR"):
            return "STATIONARY_HEAT_SOURCE"
        if det_id.startswith("NSE"):
            return "NOISE"
        return "WILDFIRE_CANDIDATE"

    metrics: dict[str, tuple[float, float]] = {}
    for cls in classes:
        tp = sum(
            1 for d in all_dets if oracle_label(d.detection_id) == cls and d.classification == cls
        )
        fp = sum(
            1 for d in all_dets if oracle_label(d.detection_id) != cls and d.classification == cls
        )
        fn = sum(
            1 for d in all_dets if oracle_label(d.detection_id) == cls and d.classification != cls
        )
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        metrics[cls] = (prec, rec)
        print(f"[ORACLE] {cls}: precision={prec:.3f}, recall={rec:.3f} (TP={tp}, FP={fp}, FN={fn})")
        assert prec >= 0.95
        assert rec >= 0.95

    # Verify scientific honesty: all clustered incident footprints are "estimated"
    for inc in incidents:
        assert inc.boundary_status == "estimated"
        assert inc.area_km2 > 0
        assert inc.detection_count == 22  # 8 + 14

    # Verify EONET cross-match on Kabylie incident
    kab_inc = next(inc for inc in incidents if abs(inc.centroid_lat - 36.66) < 0.1)
    assert kab_inc.eonet_event_id == "EONET_KAB_1"

    # Verify API endpoints
    inc_resp = client.get("/api/v1/incidents")
    assert inc_resp.status_code == 200
    assert len(inc_resp.json()) == 3

    hist_resp = client.get(f"/api/v1/incidents/{kab_inc.id}/history")
    assert hist_resp.status_code == 200
    snaps = hist_resp.json()
    assert len(snaps) == 2
    assert snaps[0]["trend"] == "NEW"
    assert snaps[1]["trend"] == "GROWING"
    assert snaps[1]["area_delta_pct"] > 0

    hs_resp = client.get("/api/v1/heat-sources")
    assert hs_resp.status_code == 200
    assert len(hs_resp.json()) == 5
