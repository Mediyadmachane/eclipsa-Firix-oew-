from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any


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
