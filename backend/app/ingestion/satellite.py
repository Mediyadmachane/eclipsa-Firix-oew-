"""Provider-independent contract for point observations from satellite sensors."""

from dataclasses import dataclass
from typing import Iterable, Protocol

from .sources import Record


@dataclass(frozen=True)
class SatelliteObservation:
    """Canonical thermal observation fields plus the unmodified source row."""

    detection_id: str
    latitude: str | float
    longitude: str | float
    acquired_at: str
    frp_mw: str | float | None = None
    confidence: str | float | None = None
    satellite: str | None = None
    daynight: str | None = None
    raw: dict | None = None

    def as_record(self) -> Record:
        fields = {
            "detection_id": self.detection_id,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "acq_time": self.acquired_at,
            "frp_mw": self.frp_mw,
            "confidence": self.confidence,
            "satellite": self.satellite,
            "daynight": self.daynight,
        }
        if self.raw and "__extra__" in self.raw:
            fields["__extra__"] = self.raw["__extra__"]
        return Record("detection", self.raw or fields, fields)


class SatelliteProvider(Protocol):
    """Contract implemented by each satellite observation provider adapter."""

    name: str
    mode: str
    filename: str
    metadata: dict

    def observations(self) -> Iterable[SatelliteObservation]: ...


class SatelliteAdapter:
    """Bridge canonical provider observations into the shared ingestion pipeline."""

    def records(self) -> Iterable[Record]:
        for observation in self.observations():
            yield observation.as_record()
