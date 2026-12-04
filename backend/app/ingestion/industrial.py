"""Local adapter for the World Bank individual gas-flare reference layer."""

from collections import defaultdict
from hashlib import sha256
from math import isfinite
from pathlib import Path

from openpyxl import load_workbook

from .sources import Record, SourceError

SOURCE_URL = (
    "https://www.worldbank.org/en/programs/gasflaringreduction/global-flaring-data"
)
RELEASE = "Individual flare location estimates, 2012-2025"
ATTRIBUTION = (
    "World Bank; NOAA; Payne Institute for Public Policy, Colorado School of Mines"
)
FILENAME = "Flare-Volume-Estimates-by-individual-Flare-Location-2012-2025.xlsx"


class WorldBankGasFlares:
    """Read the official workbook and emit one canonical record per flare location."""

    name = "worldbank.gas_flares"
    mode = "local"

    def __init__(self, directory: Path):
        self.path = directory / FILENAME
        self.filename = FILENAME
        self.metadata = {
            "source_url": SOURCE_URL,
            "release": RELEASE,
            "attribution": ATTRIBUTION,
            "sheet": "Dashboard_file",
        }

    def records(self):
        digest = sha256()
        with self.path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        self.metadata["sha256"] = digest.hexdigest()

        workbook = load_workbook(self.path, read_only=True, data_only=True)
        try:
            if "Dashboard_file" not in workbook.sheetnames:
                raise SourceError("World Bank workbook is missing Dashboard_file")
            rows = workbook["Dashboard_file"].iter_rows(values_only=True)
            header = next(rows, None)
            required = (
                "id",
                "lat",
                "lon",
                "Country",
                "BCM",
                "MMSCFD",
                "Year",
                "Field type",
                "Operator",
                "Field name",
                "Location",
                "Flare Level",
                "Flaring Vol (million m3)",
            )
            if header is None or tuple(header) != required:
                raise SourceError("Unexpected World Bank flare workbook schema")

            sites = {}
            for position, values in enumerate(rows, 2):
                if values is None or not any(value is not None for value in values):
                    continue
                row = dict(zip(required, values, strict=True))
                source_id = str(row["id"] or "").strip()
                if not source_id:
                    raise SourceError(f"Missing flare ID at workbook row {position}")
                try:
                    latitude, longitude = float(row["lat"]), float(row["lon"])
                    year = int(row["Year"])
                except (TypeError, ValueError) as exc:
                    raise SourceError(
                        f"Invalid flare coordinates or year at workbook row {position}"
                    ) from exc

                # IDs are intended to identify locations. Include coordinates in the
                # key so historical coordinate corrections remain distinct sites.
                key = (source_id, latitude, longitude)
                site = sites.setdefault(
                    key,
                    {
                        "source_id": source_id,
                        "name": str(row["Field name"] or source_id),
                        "source_type": "gas_flare",
                        "country": str(row["Country"] or "Unknown"),
                        "latitude": latitude,
                        "longitude": longitude,
                        "active_years": set(),
                        "annual_data": defaultdict(list),
                    },
                )
                site["active_years"].add(year)
                site["annual_data"][str(year)].append(
                    {
                        "bcm": self._number(row["BCM"]),
                        "mmscfd": self._number(row["MMSCFD"]),
                        "flaring_volume_million_m3": self._number(
                            row["Flaring Vol (million m3)"]
                        ),
                        "field_type": row["Field type"],
                        "operator": row["Operator"],
                        "location": row["Location"],
                        "flare_level": row["Flare Level"],
                    }
                )

            self.metadata["source_rows"] = sum(
                len(annual_rows)
                for site in sites.values()
                for annual_rows in site["annual_data"].values()
            )
            self.metadata["location_count"] = len(sites)
            for site in sites.values():
                site["active_years"] = sorted(site["active_years"])
                site["annual_data"] = dict(site["annual_data"])
                site.update(
                    source_url=SOURCE_URL,
                    release=RELEASE,
                    attribution=ATTRIBUTION,
                )
                yield Record("industrial_heat_source", site)
        finally:
            workbook.close()

    @staticmethod
    def _number(value):
        if value is None:
            return None
        try:
            number = float(value)
            return number if isfinite(number) and number >= 0 else None
        except (TypeError, ValueError):
            return None
