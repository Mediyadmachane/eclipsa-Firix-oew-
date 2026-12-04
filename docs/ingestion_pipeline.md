# Import and recovery

The local registry reads UTF-8 CSV or JSON directly, including a UTF-8 BOM. Supply track2_earthwatch.zip or these exact filenames in data/raw/mentor.

| File | Source | Record |
|---|---|---|
| firms_thermal_detections_15000.csv | mentor.firms | detection |
| eonet_curated_events_5000.json | mentor.eonet | event with observations |
| wind_and_terrain_grid_6000.csv | mentor.grid | grid sample |
| geofences_and_uav_depots.json | mentor.assets | protected_geofences followed by uav_depots |

The static mentor registry remains unchanged. Satellite providers implement the provider-independent `SatelliteProvider` contract in `app.ingestion.satellite` and emit canonical `SatelliteObservation` records, which enter the same detection validation and persistence path. NASA FIRMS is one separate implementation (`Firms`); it is opt-in through the `firms` CLI and still requires `FIRMS_API_KEY`.

ZIP members are read in place by unique basename. No archive extraction writes to disk. Run metadata includes the member, file SHA-256 and any JSON document fields outside the record arrays, including the feed title. JSONB preserves parsed values and unknown fields. The original file remains authoritative for byte order, whitespace and CSV quoting. Duplicate JSON keys or ambiguous CSV headers fail the source.

## Commit and replay

One run per source starts before reading. BATCH_SIZE defaults to 500 and controls bulk operations within a single transaction per source. A bad record is audited and processing continues. A document or database failure rolls back that source, including its raw inserts, then records failure separately when the database is available. Other files can succeed independently. A crash or outage can leave a running marker. Inspect logs and active jobs before retrying. There is no automatic reset or deletion.

Each successful run counts source records once. Accepted means at least one normalized row was inserted. Duplicate means the key already existed and no new observation was added. Rejected means required validation failed. Warnings count individual issues, including those on duplicates. Errors count rejected records or a fatal run failure. A completed run can contain rejections. JSON reports list exceptional positions, issues and counts. A report write failure logs a warning and leaves database evidence intact.

The first valid normalized value wins. When a duplicate key has a different raw payload, the importer warns for review, even if the difference is formatting. Events may add observations to an existing parent. Parent metadata stays at its first version. Raw attempts remain separate on every replay. Review conflicts before deriving measurements. See [normalization rules](data_dictionary.md).

## Optional remote imports

Only explicit CLI commands contact external services. Local, API and reserved stream modes have distinct provenance. The health check indicates FIRMS key presence without testing connectivity. Configure FIRMS_BASE_URL, FIRMS_API_KEY, EONET_BASE_URL, REQUEST_TIMEOUT (seconds) and RETRIES. Use trusted HTTPS endpoints. Recreate the API container after environment changes. Never log request URLs containing a key.

```sh
docker compose exec api python -m app.cli eonet 2026-11-27 2026-11-30
docker compose exec api python -m app.cli firms VIIRS_SNPP_NRT "0,30,10,38" 2026-11-27 --days 2
```

The [FIRMS Area API](https://firms.modaps.eosdis.nasa.gov/api/area/) adapter requires a key, product, world or west/south/east/north box, start date and 1–5 days. Use `--` before positional arguments when a west coordinate starts with a minus sign, placing options first. It combines acquisition date and padded HHMM in UTC, maps frp, and derives an ID from source coordinate strings, satellite, instrument and time. Changes in upstream formatting may change this fallback ID. Product is part of source. Missing configuration produces a failed run without blocking startup.

The [EONET v3](https://eonet.gsfc.nasa.gov/docs/v3) adapter queries all statuses in inclusive windows of up to seven days. Validate live coverage, supported products, date boundaries and any upstream caps before operational use. HTTP tests use mock transports. Network failures, 429 and selected transient 5xx responses retry with exponential delays. Numeric Retry-After is respected. Long or date-based waits stop the run for later retry. No live availability guarantee is implied.

## Industrial heat-source reference layer

`industrial-flares` imports the World Bank individual gas-flare location workbook into its own `industrial_heat_sources` PostGIS layer. It does not mix known flare sites with satellite detections and does not treat proximity as a verified incident label. Place the official workbook at `data/raw/industrial/Flare-Volume-Estimates-by-individual-Flare-Location-2012-2025.xlsx`, then run `docker compose exec api python -m app.cli industrial-flares`. The adapter reads the `Dashboard_file` worksheet, groups yearly measurements by flare location, records the workbook SHA-256 and source metadata, and retains the yearly reports. The file is intentionally ignored by Git.

The layer is sourced from the [World Bank Global Gas Flaring Data](https://www.worldbank.org/en/programs/gasflaringreduction/global-flaring-data), with attribution to the World Bank, NOAA, and Payne Institute for Public Policy at Colorado School of Mines. It is a gas-flare reference layer, not a complete inventory of industrial heat sources or proof that any nearby satellite detection is industrial.
