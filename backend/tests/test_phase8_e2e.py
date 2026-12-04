from __future__ import annotations

import json
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.engines.alerts import evaluate_alerts
from app.engines.fire import classify_detections, cluster_and_build_incidents
from app.engines.spread import compute_incident_spread_and_threats
from app.ingestion.importer import import_dataset_zip


def _build_e2e_zip(tmp_path: Path) -> Path:
    zip_path = tmp_path / "e2e_earthwatch.zip"
    base = datetime(2026, 11, 27, 8, 0, tzinfo=UTC)
    firms_lines = ["detection_id,latitude,longitude,acq_time,frp_mw,confidence,satellite,daynight"]

    # 1 flare site (55 detections, low CV)
    for k in range(55):
        dt = base + timedelta(hours=k * 1.5)
        firms_lines.append(
            f"FLR_E2E_{k},{31.68 + (k % 3) * 0.001:.4f},{6.07 + (k // 20) * 0.001:.4f},"
            f"{dt.isoformat()},48.0,high,VIIRS_SNPP,D"
        )
    # 1 Kabylie wildfire (10 detections)
    for k in range(10):
        dt = base + timedelta(hours=2 + k * 0.2)
        firms_lines.append(
            f"KAB_E2E_{k},{36.66 + (k % 3) * 0.004:.4f},{4.22 + (k // 3) * 0.004:.4f},"
            f"{dt.isoformat()},{50 + k * 5},90,NOAA-20,D"
        )
    # 1 Chlef wildfire (8 detections)
    for k in range(8):
        dt = base + timedelta(hours=3 + k * 0.2)
        firms_lines.append(
            f"CHL_E2E_{k},{36.05 + (k % 3) * 0.004:.4f},{1.38 + (k // 3) * 0.004:.4f},"
            f"{dt.isoformat()},{45 + k * 4},high,VIIRS_SNPP,D"
        )

    eonet = json.dumps(
        {
            "events": [
                {
                    "id": "EONET_KAB",
                    "title": "Kabylie Fire",
                    "category": "wildfires",
                    "date": (base + timedelta(hours=3)).isoformat(),
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [4.20, 36.64],
                                [4.26, 36.64],
                                [4.26, 36.69],
                                [4.20, 36.69],
                                [4.20, 36.64],
                            ]
                        ],
                    },
                }
            ]
        }
    )

    wind_lines = [
        "grid_id,lat,lon,timestamp,wind_speed_kmh,wind_bearing_deg,terrain_slope_deg,fuel_dryness_index",
        f"G_KAB,36.66,4.22,{base.isoformat()},16.0,270.0,10.0,0.82",
        f"G_CHL,36.05,1.38,{base.isoformat()},18.0,240.0,12.0,0.85",
    ]
    geofences = json.dumps(
        {
            "geofences": [
                {
                    "zone_id": "GF_KAB_EAST",
                    "name": "Djurdjura East Forest",
                    "category": "forest",
                    "priority": "CRITICAL",
                    "polygon": [[36.63, 4.26], [36.63, 4.32], [36.69, 4.32], [36.69, 4.26]],
                }
            ],
            "depots": [
                {
                    "depot_id": "DEPOT-TIZI",
                    "name": "Tizi Ouzou",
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
        zf.writestr("firms_thermal_detections_15000.csv", "\n".join(firms_lines))
        zf.writestr("eonet_curated_events_5000.json", eonet)
        zf.writestr("wind_and_terrain_grid_6000.csv", "\n".join(wind_lines))
        zf.writestr("geofences_and_uav_depots.json", geofences)
    return zip_path


def test_end_to_end_pipeline_and_demo_flow(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    zip_path = _build_e2e_zip(tmp_path)
    import_dataset_zip(db_session, zip_path=zip_path)
    classify_detections(db_session)
    incidents = cluster_and_build_incidents(db_session)
    assert len(incidents) == 2

    for inc in incidents:
        compute_incident_spread_and_threats(db_session, inc)
    evaluate_alerts(db_session)

    kab = next(i for i in incidents if abs(i.centroid_lat - 36.66) < 0.1)
    chl = next(i for i in incidents if abs(i.centroid_lat - 36.05) < 0.1)

    # Plan Chlef -> NO-GO by range; Kabylie -> GO
    assert (
        client.post(
            "/api/v1/uav/plan", json={"incident_id": chl.id, "depot_id": "DEPOT-TIZI"}
        ).json()["feasibility_status"]
        == "NO_GO"
    )
    msn = client.post(
        "/api/v1/uav/missions", json={"incident_id": kab.id, "depot_id": "DEPOT-TIZI"}
    ).json()
    assert msn["feasibility_status"] in ("GO", "PARTIAL")

    mid = msn["id"]
    assert client.post(f"/api/v1/uav/missions/{mid}/start").status_code == 200
    assert (
        client.post(f"/api/v1/uav/missions/{mid}/tick", json={"sim_seconds": 120}).status_code
        == 200
    )

    # Storm abort mid-mission
    inj = client.post(
        "/api/v1/events/inject",
        json={
            "wind_override": {"grid_id": "G_KAB", "wind_speed_kmh": 50.0, "wind_bearing_deg": 260.0}
        },
    )
    assert inj.status_code == 200
    assert any(d["decision"] == "ABORT_AND_RETURN" for d in inj.json()["decisions"])
