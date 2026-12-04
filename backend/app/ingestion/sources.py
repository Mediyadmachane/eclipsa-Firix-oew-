"""File and network adapters share the same input envelope."""

import csv
import io
import json
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Iterable, Literal, Protocol
from zipfile import ZipFile


class SourceError(Exception):
    pass


@dataclass
class Record:
    kind: str
    payload: object
    fields: dict | None = None


class Adapter(Protocol):
    name: str
    mode: Literal["local", "api", "stream"]
    filename: str
    metadata: dict

    def records(self) -> Iterable[Record]: ...


FILES = {
    "firms_thermal_detections_15000.csv": ("mentor.firms", "detection"),
    "eonet_curated_events_5000.json": ("mentor.eonet", {"events": "event"}),
    "wind_and_terrain_grid_6000.csv": ("mentor.grid", "environment"),
    "geofences_and_uav_depots.json": (
        "mentor.assets",
        {"protected_geofences": "zone", "uav_depots": "depot"},
    ),
}


def csv_rows(text, required=()):
    reader = csv.DictReader(
        io.StringIO(text, newline=""), restkey="__extra__", strict=True
    )
    keys = reader.fieldnames or []
    if (
        not keys
        or len(set(keys)) != len(keys)
        or "__extra__" in keys
        or not set(required) <= set(keys)
    ):
        raise SourceError("Invalid CSV header")
    yield from reader


def unique_object(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise SourceError("Repeated JSON key")
    return obj


def json_rows(text, collections, metadata):
    doc = json.loads(text, object_pairs_hook=unique_object)
    if not isinstance(doc, dict):
        raise SourceError("Expected JSON object")
    metadata.update({k: v for k, v in doc.items() if k not in collections})
    for key, kind in collections.items():
        if not isinstance(doc.get(key), list):
            raise SourceError("Missing JSON collection")
        for row in doc[key]:
            yield Record(kind, row)


@dataclass
class Local:
    directory: Path
    filename: str
    name: str
    layout: str | dict
    mode: str = "local"
    metadata: dict = field(default_factory=dict)

    def read(self):
        archive = self.directory / "track2_earthwatch.zip"
        if archive.exists():
            with ZipFile(archive) as z:
                matches = [
                    f for f in z.infolist() if Path(f.filename).name == self.filename
                ]
                if len(matches) != 1:
                    raise SourceError("Expected exactly one matching archive member")
                self.metadata.update(archive=archive.name, member=matches[0].filename)
                return z.read(matches[0])
        return (self.directory / self.filename).read_bytes()

    def records(self):
        data = self.read()
        self.metadata["sha256"] = sha256(data).hexdigest()
        text = data.decode("utf-8-sig")
        if isinstance(self.layout, str):
            for row in csv_rows(text):
                yield Record(self.layout, row)
        else:
            yield from json_rows(text, self.layout, self.metadata)


def mentor(directory):
    return [Local(directory, file, *spec) for file, spec in FILES.items()]
