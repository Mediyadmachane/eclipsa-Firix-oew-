from __future__ import annotations

import json

from app.core.config import Settings
from app.ingestion.adapters import NasaEonetAdapter, NasaFirmsAdapter


def test_firms_adapter_disabled_without_key() -> None:
    adapter = NasaFirmsAdapter(map_key="", settings=Settings(FIRMS_MAP_KEY=""))
    st = adapter.status()
    assert st.enabled is False
    assert st.mode == "missing_api_key"


def test_firms_adapter_parses_csv_response(monkeypatch) -> None:
    sample_csv = (
        "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight\n"
        "36.66,4.22,330.1,0.4,0.4,2026-12-04,1015,N,VIIRS,h,2.0NRT,290.1,42.5,D\n"
    )
    adapter = NasaFirmsAdapter(map_key="DEMO_KEY_TEST")
    monkeypatch.setattr(adapter, "fetch_raw_csv", lambda: sample_csv)
    rows = adapter.fetch_records()
    assert len(rows) == 1
    assert rows[0]["frp"] == "42.5"
    assert "DEMO_KEY_TEST" in adapter.build_url()


def test_eonet_adapter_filters_bbox(monkeypatch) -> None:
    sample_payload = {
        "events": [
            {
                "id": "EONET_ALG",
                "title": "Kabylie Wildfire",
                "geometry": [{"type": "Point", "coordinates": [4.25, 36.66]}],
            },
            {
                "id": "EONET_USA",
                "title": "California Wildfire",
                "geometry": [{"type": "Point", "coordinates": [-120.5, 38.5]}],
            },
        ]
    }
    adapter = NasaEonetAdapter(bbox_lonlat=(-9.0, 27.0, 12.0, 38.5))
    monkeypatch.setattr(adapter, "fetch_raw_json", lambda: json.loads(json.dumps(sample_payload)))
    regional = adapter.fetch_records(filter_region=True)
    assert len(regional) == 1
    assert regional[0]["id"] == "EONET_ALG"
