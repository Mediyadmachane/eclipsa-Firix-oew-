# Orbital Earth-Watch (OEW)

**Eclipsa Hackathon — Track 02**  
Space-to-ground wildfire hazard radar + **SIMULATED** UAV reconnaissance command platform for Algeria / North Africa / Mediterranean.

> **Operational & Scientific Honesty Disclaimer**  
> - Thermal detections are pixel-center point estimates (375 m – 1 km), **not** verified fire perimeters. Clustered footprints are always marked `boundary_status = "estimated"`; `boundary_status = "verified"` is reserved strictly for verified sources (e.g. EONET polygons).  
> - Fire spread projections and Estimated Time to Impact (ETI) use a **simplified, non-validated operational elliptical model**.  
> - All UAV flight operations, wind-triangle routing, battery consumption, and telemetry streams are **SIMULATED only**.

---

## Architecture Overview

```
+-------------------------------------------------------------------+
|                   Next.js + react-leaflet UI (:3000)              |
|  Full-screen map | Time slider | Incident ETI | Alerts | UAV Sim  |
+-----------------------------+-------------------------------------+
                              | REST (/api/v1) + WebSocket (/ws)
+-----------------------------v-------------------------------------+
|                    FastAPI Backend (:8000)                        |
|  ingestion/  ->  engines/fire  ->  engines/spread  ->  alerts/    |
|                                         |                         |
|                                    engines/uav (planner+sim+adapt)|
+-----------------------------+-------------------------------------+
                              | SQLAlchemy 2.x + GeoAlchemy2
+-----------------------------v-------------------------------------+
|              PostgreSQL 16 + PostGIS 3.4 (SRID 4326)              |
|  GiST spatial indexes | JSONB raw payloads | Quarantine table     |
+-------------------------------------------------------------------+
```

## Dataset Status (`data/raw/track2_earthwatch.zip`)

Place the mentor dataset archive at `data/raw/track2_earthwatch.zip` before seeding.  
OEW never invents or fabricates `track2_earthwatch.zip` if it is absent; instead, the ingestion CLI and seed command report its absence clearly while keeping the entire pipeline ready.

When present, `python -m app.ingestion.seed` handles:
- `firms_thermal_detections_15000.csv`: SHA-256 + `detection_id` deduplication, sentinel (`lat=999`, `lon=-999`, `frp_mw=-999`) & `BAD_TS` quarantining, mixed timestamp normalization to UTC, mixed text/numeric confidence without inventing percentages for text labels, and partial-row preservation.
- `eonet_curated_events_5000.json`: preserves GeoJSON `[lon, lat]` coordinates across all categories; only `wildfires` are matched to incidents (`Polygon` -> `verified`, `Point` -> `estimated`).
- `wind_and_terrain_grid_6000.csv`: 50 grid points × 120 hourly steps with mixed timestamps.
- `geofences_and_uav_depots.json`: normalizes geofence `[lat, lon]` polygons to PostGIS `(lon, lat)` (`SRID 4326`).

---

## Quick Start (Docker Compose)

```bash
cp .env.example .env
# Place track2_earthwatch.zip in data/raw/track2_earthwatch.zip
docker compose up --build
```

- **Frontend Command UI**: http://localhost:3000
- **OpenAPI / Swagger Docs**: http://localhost:8000/docs
- **OpenAPI JSON**: http://localhost:8000/api/v1/openapi.json

### Manual Seed / Import Commands

```bash
# Import dataset only (Phase 1 CLI)
docker compose exec backend python -m app.ingestion.import_dataset

# Full seed: import + classify + cluster + spread/threats + initial alerts
docker compose exec backend python -m app.ingestion.seed
```

---

## Core Algorithms & Configuration

All thresholds and coefficients live in `backend/app/core/config.py` (`Settings`) and architectural trade-offs are documented in [docs/DECISIONS.md](docs/DECISIONS.md).

1. **Fire Classification & Clustering (`app/engines/fire/`)**:
   - `STATIONARY_HEAT_SOURCE`: BallTree haversine neighborhood (`>= 50` detections in `1.0 km`, `>= 3` days or `>= 6` passes, FRP CV `< 0.25`).
   - `NOISE`: isolated detections (`0` spatiotemporal neighbors in `2.0 km` / `12 h`) with low/missing confidence.
   - `WILDFIRE_CANDIDATE`: clustered per 6 h rolling window via haversine `DBSCAN(eps=1.5 km, min_samples=5)`, linked across windows, concave/convex hull buffered by `0.375 km` pixel half-width (`boundary_status="estimated"`), cross-checked with EONET wildfires.
2. **Wind-Coupled Spread (`app/engines/spread/`)**:
   - Nearest wind/terrain grid point + linear/circular temporal interpolation.
   - `WIND_BEARING_CONVENTION` (`"from"` default -> downwind = `(bearing + 180) % 360`; single config flag).
   - `R = R0 * (1 + 0.08 * wind_kmh) * (1 + 0.03 * slope_deg) * (0.5 + fuel_dryness_index)`, `LB = 1 + 0.1 * wind_kmh`, projected for `1h / 3h / 6h`.
   - ETI = distance from footprint edge to geofence boundary along spread bearing / spread rate.
3. **Smart Alerts (`app/engines/alerts/`)**:
   - Stateful deduplication per `(incident_id, alert_type, zone_key)` with 30 min cooldown, immediate fire on `NEW_THREAT`, `ESCALATION` (`+25%` area, `+30%` FRP, or severity up), or new/escalating `GEOFENCE_THREAT`.
4. **UAV Wind Triangle, Boustrophedon & Adaptation (`app/engines/uav/`)**:
   - Leg-by-leg 2D wind triangle (ground speed, crab angle, head/crosswind).
   - Long-axis boustrophedon coverage with `15%` swath overlap, checking `battery >= mandatory_rtb_reserve_pct + return_leg_battery` at **every** waypoint; falls back to partial coverage or `NO_GO`.
   - Live event injection (`POST /api/v1/events/inject`) triggers full pipeline recomputation and `CONTINUE` / `REROUTE` / `ABORT_AND_RETURN` / `GROUND` decisions.

---

## Local Development & Tests

```bash
# Backend
cd backend
pytest -v
ruff check app tests alembic

# Frontend
cd frontend
npm run typecheck
npm run build
```

See [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) for the scripted 5-minute hackathon demo.
