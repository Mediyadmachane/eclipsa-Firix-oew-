# Raw Mentor Dataset Directory

Place `track2_earthwatch.zip` in this directory (`data/raw/track2_earthwatch.zip`) before running ingestion or `docker compose up`.

Expected files inside `track2_earthwatch.zip`:
- `firms_thermal_detections_15000.csv`
- `eonet_curated_events_5000.json`
- `wind_and_terrain_grid_6000.csv`
- `geofences_and_uav_depots.json`

The pipeline never invents or overwrites `track2_earthwatch.zip`.
