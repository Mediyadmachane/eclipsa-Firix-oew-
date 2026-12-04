# Architecture & Engineering Decisions (`docs/DECISIONS.md`)

All assumptions, coordinate conventions, thresholds, and non-obvious trade-offs are recorded here.

---

## DEC-001: Missing Mentor Dataset Handling (`track2_earthwatch.zip`)
- **Decision**: At inspection time, `data/raw/track2_earthwatch.zip` is not present in the workspace. Build the complete ingestion pipeline, quarantine reporting, DB models, engines, API, and UI without fabricating a fake `track2_earthwatch.zip`, and test against explicit minimal fixtures matching the documented schema and edge cases.
- **Alternatives**: Generate a synthetic 15,205-row archive under `data/raw/track2_earthwatch.zip`.
- **Reason**: Strictly prohibited by project rules ("Never delete it, never overwrite it, never replace it with invented data. If it is missing, build the pipeline, say so clearly, and invent nothing.").

## DEC-002: Coordinate Order Normalization (SRID 4326)
- **Decision**: Normalize all geometries to `(longitude, latitude)` / PostGIS `SRID 4326` at ingest.
  - `firms_thermal_detections_15000.csv`: explicit `latitude`, `longitude` columns -> `(lon, lat)`.
  - `eonet_curated_events_5000.json`: GeoJSON `[lon, lat]` rings/points -> validated and stored as `(lon, lat)`.
  - `geofences_and_uav_depots.json`: geofence polygons are `[lat, lon]` -> swapped to `(lon, lat)` at ingest and closed if unclosed; depots have explicit `lat`, `lon` -> `(lon, lat)`.
- **Alternatives**: Store raw coordinate order and convert on read.
- **Reason**: Single canonical PostGIS spatial reference (`SRID 4326`, `(lon, lat)`) avoids silent axis-swap bugs in `ST_Intersects`, `ST_Distance`, and GeoJSON API outputs.

## DEC-003: Sentinel & Timestamp Quarantine Policy
- **Decision**: Records with out-of-range coordinates (`abs(lat) > 90` or `abs(lon) > 180`, e.g. `lat=999` / `lon=-999`), sentinel `frp_mw < 0` (e.g. `-999`), unparseable timestamps (`BAD_TS`), or invalid geometries are inserted into `quarantined_records` with explicit `source_file`, `natural_key`, `reason`, and raw JSONB `payload`. Partial records with valid coordinates + valid timestamp but null `frp_mw`, `confidence`, `daynight`, or `satellite` (including `"UNKNOWN"`) are imported as `is_partial=True` with nulls preserved (never invented).
- **Alternatives**: Drop invalid rows silently or impute defaults for missing `frp_mw`/`confidence`.
- **Reason**: Scientific honesty & auditability; every input row is accounted for in `import_batches` (`total_rows = valid_rows + partial_rows + duplicate_rows + rejected_rows`).

## DEC-004: Confidence Mapping (Categorical + Numeric, Never Invented)
- **Decision**: Store `confidence_raw` (original string), `confidence_level` (`"low" | "nominal" | "high" | None`), and `confidence_pct` (`float | None`).
  - If raw value is numeric `0..100`: `confidence_pct = val`, `confidence_level` mapped via config thresholds (`< 30` -> `low`, `30..79` -> `nominal`, `>= 80` -> `high`).
  - If raw value is text (`low`/`nominal`/`high`, case-insensitive): `confidence_level` preserved, `confidence_pct = None` (never fabricated).
- **Alternatives**: Assign arbitrary percentages (e.g. 25/50/90) to text confidence levels.
- **Reason**: Rule forbids inventing numbers for text levels.

## DEC-005: Dual-Dialect Persistence (PostgreSQL+PostGIS Production, Spatial-Capable SQLite Fallback for Local Tests)
- **Decision**: Production & Docker Compose use PostgreSQL 16 + PostGIS 3.4 with `GeoAlchemy2` `Geometry(..., srid=4326)` and `JSONB` columns + GiST indexes. For local CI/unit testing without a running Postgres daemon, a lightweight SQLAlchemy `TypeDecorator` layer (`app/db/types.py`) maps `Geometry` to WKT/GeoJSON text and `JSONB` to `JSON` when dialect is `sqlite`, while emitting native `Geometry` / `JSONB` on `postgresql`. Spatial queries in Python engines use Shapely when running against SQLite and PostGIS SQL when running against PostgreSQL.
- **Alternatives**: Mock the entire DB layer in tests.
- **Reason**: Allows real end-to-end FastAPI + SQLAlchemy + Alembic schema & repository integration tests in environments without Docker/Postgres while keeping 100% authentic PostGIS DDL and queries in Docker Compose.

## DEC-006: Wind Bearing Convention & Simplified Spread Model
- **Decision**: Default `WIND_BEARING_CONVENTION = "from"` (standard meteorological wind direction: bearing is the compass direction the wind blows *from*, so fire spreads downwind along `(wind_bearing_deg + 180) % 360`). Configurable via a single flag `WIND_BEARING_CONVENTION` (`"from" | "to"`) in `app/core/config.py`.
- **Alternatives**: Hardcode `"to"` vector convention.
- **Reason**: Meteorological datasets (ERA5/Open-Meteo/NOAA) report wind *from* direction by default (e.g. 236° WSW blowing ENE toward 56° across North Africa/Mediterranean). Exposing one config flag lets operators flip immediately if an incoming wind grid uses `"to"` vectors.
- **Operational Disclaimer**: Spread rate `R = R0 * (1 + 0.08*wind_kmh) * (1 + 0.03*slope_deg) * (0.5 + fuel_dryness_index)` with `R0 = 0.5 km/h` and elliptical `LB = 1 + 0.1*wind_kmh` is a simplified, non-validated operational projection (not a physics-grade Rothermel/FARSITE simulation).

## DEC-007: UAV Route Orientation & Battery Energy Model (SIMULATED)
- **Decision**: Boustrophedon coverage lanes are oriented parallel to the **long axis** of the incident footprint's minimum rotated rectangle, with lane spacing `sensor_swath_m * (1 - 0.15)`. Battery draw is linear in flight time (`100% / max_battery_min` per minute), evaluated per leg using the exact wind triangle ground speed and checked at every waypoint for safe RTB against the wind plus `mandatory_rtb_reserve_pct`.
- **Alternatives**: Fixed North-South / East-West lanes or crosswind-only lanes.
- **Reason**: Long-axis orientation minimizes turnaround count and total non-scanning turning overhead on elongated wind-driven fire footprints, while the wind-triangle check accounts for headwind/tailwind asymmetry on every scan and RTB leg. All UAV operations are SIMULATED only.


