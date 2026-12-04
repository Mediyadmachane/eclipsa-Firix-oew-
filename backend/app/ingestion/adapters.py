from __future__ import annotations

import csv
import io
import json
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.core.config import Settings, get_settings


@dataclass(frozen=True)
class AdapterStatus:
    name: str
    enabled: bool
    mode: str
    note: str


class BaseDataSourceAdapter(ABC):
    """Interface for optional external adapters (FIRMS, EONET, Open-Meteo, OSM Overpass).

    The offline mentor dataset is always the primary default source.
    """

    name: str = "base"

    @abstractmethod
    def status(self) -> AdapterStatus: ...

    @abstractmethod
    def fetch_records(self, since: datetime | None = None) -> list[dict[str, Any]]: ...


class DisabledLiveAdapter(BaseDataSourceAdapter):
    """Safe offline placeholder when ENABLE_LIVE_ADAPTERS is false."""

    def __init__(self, name: str, note: str) -> None:
        self.name = name
        self._note = note

    def status(self) -> AdapterStatus:
        return AdapterStatus(
            name=self.name,
            enabled=False,
            mode="offline_dataset_only",
            note=self._note,
        )

    def fetch_records(self, since: datetime | None = None) -> list[dict[str, Any]]:
        return []


class NasaEonetAdapter(BaseDataSourceAdapter):
    """Optional live adapter for NASA EONET v3 public API (no API key required)."""

    name = "nasa_eonet_v3"
    BASE_URL = "https://eonet.gsfc.nasa.gov/api/v3/events"

    def __init__(
        self,
        category: str = "wildfires",
        days: int = 10,
        bbox_lonlat: tuple[float, float, float, float] = (-9.0, 27.0, 12.0, 38.5),
        timeout_sec: float = 20.0,
    ) -> None:
        self.category = category
        self.days = days
        self.bbox_lonlat = bbox_lonlat  # (min_lon, min_lat, max_lon, max_lat)
        self.timeout_sec = timeout_sec

    def status(self) -> AdapterStatus:
        return AdapterStatus(
            name=self.name,
            enabled=True,
            mode="public_api_no_key",
            note="NASA EONET v3 public events API",
        )

    def build_url(self) -> str:
        params = urllib.parse.urlencode(
            {
                "category": self.category,
                "days": self.days,
                "status": "open",
            }
        )
        return f"{self.BASE_URL}?{params}"

    def fetch_raw_json(self) -> dict[str, Any]:
        req = urllib.request.Request(
            self.build_url(),
            headers={"User-Agent": "Orbital-Earth-Watch/0.1"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def filter_bbox(self, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        min_lon, min_lat, max_lon, max_lat = self.bbox_lonlat
        matched: list[dict[str, Any]] = []
        for ev in events:
            geoms = ev.get("geometry") or []
            if not isinstance(geoms, list) or not geoms:
                continue
            latest = geoms[-1]
            coords = latest.get("coordinates")
            if (
                isinstance(coords, list)
                and len(coords) >= 2
                and isinstance(coords[0], (int, float))
            ):
                lon, lat = float(coords[0]), float(coords[1])
                if min_lon <= lon <= max_lon and min_lat <= lat <= max_lat:
                    matched.append(ev)
        return matched

    def fetch_records(
        self, since: datetime | None = None, filter_region: bool = True
    ) -> list[dict[str, Any]]:
        payload = self.fetch_raw_json()
        events = payload.get("events", [])
        return self.filter_bbox(events) if filter_region else events


class NasaFirmsAdapter(BaseDataSourceAdapter):
    """Optional live adapter for NASA FIRMS Area CSV API (requires free FIRMS_MAP_KEY)."""

    name = "nasa_firms_area"
    BASE_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"

    def __init__(
        self,
        map_key: str | None = None,
        sensor: str = "VIIRS_NOAA20_NRT",
        bbox_lonlat: tuple[float, float, float, float] = (-9.0, 27.0, 12.0, 38.5),
        days: int = 2,
        timeout_sec: float = 25.0,
        settings: Settings | None = None,
    ) -> None:
        cfg = settings or get_settings()
        self.map_key = (map_key if map_key is not None else cfg.FIRMS_MAP_KEY).strip()
        self.sensor = sensor
        self.bbox_lonlat = bbox_lonlat  # (west, south, east, north)
        self.days = max(1, min(5, days))
        self.timeout_sec = timeout_sec

    def status(self) -> AdapterStatus:
        if not self.map_key:
            return AdapterStatus(
                name=self.name,
                enabled=False,
                mode="missing_api_key",
                note=(
                    "FIRMS_MAP_KEY is not configured. Obtain a free key at "
                    "https://firms.modaps.eosdis.nasa.gov/api/map_key/"
                ),
            )
        return AdapterStatus(
            name=self.name,
            enabled=True,
            mode="live_api_key",
            note=f"NASA FIRMS {self.sensor} Area API",
        )

    def build_url(self) -> str:
        if not self.map_key:
            raise RuntimeError(
                "FIRMS_MAP_KEY is missing. Request a free key at "
                "https://firms.modaps.eosdis.nasa.gov/api/map_key/ and set FIRMS_MAP_KEY in .env."
            )
        w, s, e, n = self.bbox_lonlat
        area = f"{w},{s},{e},{n}"
        return f"{self.BASE_URL}/{self.map_key}/{self.sensor}/{area}/{self.days}"

    def fetch_raw_csv(self) -> str:
        req = urllib.request.Request(
            self.build_url(),
            headers={"User-Agent": "Orbital-Earth-Watch/0.1"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            text = resp.read().decode("utf-8-sig")
        if text.strip().lower().startswith("invalid map_key"):
            raise RuntimeError("NASA FIRMS rejected FIRMS_MAP_KEY as invalid.")
        return text

    def fetch_records(self, since: datetime | None = None) -> list[dict[str, Any]]:
        csv_text = self.fetch_raw_csv()
        reader = csv.DictReader(io.StringIO(csv_text))
        return [dict(row) for row in reader]
