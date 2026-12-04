from __future__ import annotations

import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ingestion.importer import import_dataset_zip
from app.models import (
    EonetEvent,
    Geofence,
    QuarantinedRecord,
    ThermalDetection,
    UavDepot,
    WindTerrainGrid,
)


def _build_test_zip(tmp_path: Path) -> Path:
    zip_path = tmp_path / "sample_earthwatch.zip"
    firms_csv = "\n".join(
        [
            "detection_id,latitude,longitude,acq_time,frp_mw,confidence,satellite,daynight",
            "DET_001,36.650,4.250,2026-11-27T12:00:00Z,45.2,high,VIIRS_SNPP,D",
            "DET_001,36.650,4.250,2026-11-27T12:00:00Z,45.2,high,VIIRS_SNPP,D",  # duplicate
            "DET_002,36.660,4.260,2026/11/27 13:30:00,32.0,85,NOAA-20,D",
            "DET_003,36.670,4.270,2026-11-28 02:15,,nominal,UNKNOWN,",  # partial nulls + UNKNOWN
            "DET_004,36.680,4.280,1795824000,18.5,,MODIS,N",  # epoch + null confidence
            "DET_BAD_COORD,999,-999,2026-11-28T05:00:00Z,20.0,low,MODIS,D",  # sentinel coords
            "DET_BAD_FRP,36.690,4.290,2026-11-28T06:00:00Z,-999,50,MODIS,D",  # sentinel frp
            "DET_BAD_TS,36.700,4.300,BAD_TS,10.0,low,MODIS,D",  # BAD_TS
        ]
    )
    eonet_json = json.dumps(
        {
            "events": [
                {
                    "id": "EONET_WF_POLY",
                    "title": "Kabylie Forest Wildfire",
                    "category": "wildfires",
                    "date": "2026-11-27T14:00:00Z",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [4.20, 36.60],
                                [4.35, 36.60],
                                [4.35, 36.72],
                                [4.20, 36.72],
                                [4.20, 36.60],
                            ]
                        ],
                    },
                },
                {
                    "id": "EONET_DUST_PT",
                    "title": "Sahara Dust Plume",
                    "category": "dustHaze",
                    "date": "2026-11-28T08:00:00Z",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [2.50, 31.80],  # GeoJSON [lon, lat]
                    },
                },
            ]
        }
    )
    wind_csv = "\n".join(
        [
            "grid_id,lat,lon,timestamp,wind_speed_kmh,wind_bearing_deg,terrain_slope_deg,fuel_dryness_index",
            "G01,36.65,4.25,2026-11-27T12:00:00Z,22.0,236.0,12.5,0.82",
            "G01,36.65,4.25,2026/11/27 13:00:00,25.0,240.0,12.5,0.84",
        ]
    )
    geofences_json = json.dumps(
        {
            "geofences": [
                {
                    "zone_id": "GF_KAB_PARK",
                    "name": "Djurdjura National Park",
                    "category": "forest_reserve",
                    "priority": "CRITICAL",
                    # [lat, lon] order deliberately distinct from Algeria lon (~4) vs lat (~36)
                    "polygon": [
                        [36.45, 4.10],
                        [36.45, 4.30],
                        [36.55, 4.30],
                        [36.55, 4.10],
                    ],
                }
            ],
            "depots": [
                {
                    "depot_id": "DEPOT-TIZI",
                    "name": "Tizi Ouzou Forward Base",
                    "lat": 36.71,
                    "lon": 4.05,
                    "uav_model": "OEW-Falcon-V2",
                    "max_battery_min": 55,
                    "cruise_airspeed_kmh": 65,
                    "sensor_swath_m": 450,
                    "max_safe_wind_kmh": 42,
                    "mandatory_rtb_reserve_pct": 20,
                }
            ],
        }
    )

    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("firms_thermal_detections_15000.csv", firms_csv)
        zf.writestr("eonet_curated_events_5000.json", eonet_json)
        zf.writestr("wind_and_terrain_grid_6000.csv", wind_csv)
        zf.writestr("geofences_and_uav_depots.json", geofences_json)
    return zip_path


def test_phase1_import_reconciliation_and_idempotency(db_session: Session, tmp_path: Path) -> None:
    zip_path = _build_test_zip(tmp_path)
    batches = import_dataset_zip(db_session, zip_path=zip_path)
    assert len(batches) == 4

    firms_batch = next(b for b in batches if "firms" in b.file_name)
    assert firms_batch.total_rows == 8
    assert firms_batch.valid_rows == 2  # DET_001, DET_002
    assert firms_batch.partial_rows == 2  # DET_003 (nulls+UNKNOWN), DET_004 (null conf)
    assert firms_batch.duplicate_rows == 1  # second DET_001
    assert firms_batch.rejected_rows == 3  # BAD_COORD, BAD_FRP, BAD_TS
    assert (
        firms_batch.valid_rows
        + firms_batch.partial_rows
        + firms_batch.duplicate_rows
        + firms_batch.rejected_rows
        == firms_batch.total_rows
    )

    assert db_session.execute(select(func.count(ThermalDetection.id))).scalar() == 4
    assert db_session.execute(select(func.count(QuarantinedRecord.id))).scalar() == 3

    # Text confidence never invents a numeric percentage
    det1 = db_session.execute(
        select(ThermalDetection).where(ThermalDetection.detection_id == "DET_001")
    ).scalar_one()
    assert det1.confidence_level == "high"
    assert det1.confidence_pct is None

    # Numeric confidence maps to categorical level and keeps pct
    det2 = db_session.execute(
        select(ThermalDetection).where(ThermalDetection.detection_id == "DET_002")
    ).scalar_one()
    assert det2.confidence_level == "high"
    assert det2.confidence_pct == 85.0

    # Partial detection keeps None & "UNKNOWN"
    det3 = db_session.execute(
        select(ThermalDetection).where(ThermalDetection.detection_id == "DET_003")
    ).scalar_one()
    assert det3.is_partial is True
    assert det3.frp_mw is None
    assert det3.satellite == "UNKNOWN"
    assert det3.daynight is None

    # Idempotent re-import creates 0 new rows
    import_dataset_zip(db_session, zip_path=zip_path)
    assert db_session.execute(select(func.count(ThermalDetection.id))).scalar() == 4
    assert db_session.execute(select(func.count(EonetEvent.id))).scalar() == 2
    assert db_session.execute(select(func.count(WindTerrainGrid.id))).scalar() == 2
    assert db_session.execute(select(func.count(Geofence.id))).scalar() == 1
    assert db_session.execute(select(func.count(UavDepot.id))).scalar() == 1


def test_coordinate_order_normalization(db_session: Session, tmp_path: Path) -> None:
    zip_path = _build_test_zip(tmp_path)
    import_dataset_zip(db_session, zip_path=zip_path)

    # Geofence was [lat=36.45..36.55, lon=4.10..4.30]; stored geometry must be (lon, lat)
    gf = db_session.execute(select(Geofence).where(Geofence.zone_id == "GF_KAB_PARK")).scalar_one()
    min_x, min_y, max_x, max_y = gf.geom.bounds
    assert 4.0 < min_x < 4.4 and 4.0 < max_x < 4.4  # x = longitude
    assert 36.4 < min_y < 36.6 and 36.4 < max_y < 36.6  # y = latitude

    # EONET Point was GeoJSON [lon=2.50, lat=31.80]; stored geometry must preserve (lon, lat)
    dust = db_session.execute(
        select(EonetEvent).where(EonetEvent.event_id == "EONET_DUST_PT")
    ).scalar_one()
    assert abs(dust.geom.x - 2.50) < 1e-6
    assert abs(dust.geom.y - 31.80) < 1e-6
    assert dust.boundary_status == "estimated"

    wf = db_session.execute(
        select(EonetEvent).where(EonetEvent.event_id == "EONET_WF_POLY")
    ).scalar_one()
    assert wf.boundary_status == "verified"


def test_phase1_readonly_endpoints(client: TestClient, db_session: Session, tmp_path: Path) -> None:
    zip_path = _build_test_zip(tmp_path)
    import_dataset_zip(db_session, zip_path=zip_path)

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["counts"]["detections"] == 4

    dets = client.get(
        "/api/v1/detections",
        params={"bbox": "4.24,36.64,4.27,36.68", "min_confidence": "nominal", "limit": 10},
    )
    assert dets.status_code == 200
    body = dets.json()
    assert body["total"] == 3  # DET_001, DET_002, DET_003 (DET_004 has null confidence)

    events = client.get("/api/v1/events", params={"category": "wildfires"})
    assert events.status_code == 200
    assert events.json()["total"] == 1
    assert events.json()["items"][0]["boundary_status"] == "verified"

    wind = client.get("/api/v1/wind-grid", params={"grid_id": "G01"})
    assert wind.status_code == 200
    assert wind.json()["total"] == 2

    gfs = client.get("/api/v1/geofences")
    assert gfs.status_code == 200
    assert gfs.json()[0]["zone_id"] == "GF_KAB_PARK"

    depots = client.get("/api/v1/depots")
    assert depots.status_code == 200
    assert depots.json()[0]["depot_id"] == "DEPOT-TIZI"

    reports = client.get("/api/v1/import-reports")
    assert reports.status_code == 200
    assert reports.json()["total_quarantined"] == 3


def test_cli_missing_zip_returns_nonzero(tmp_path: Path) -> None:
    from app.ingestion.import_dataset import main as cli_main

    missing = tmp_path / "does_not_exist.zip"
    exit_code = cli_main(["--zip", str(missing)])
    assert exit_code == 1

