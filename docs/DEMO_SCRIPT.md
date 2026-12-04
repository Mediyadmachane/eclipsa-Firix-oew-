# Orbital Earth-Watch (OEW) — 5-Minute Live Demo Script

**Pre-condition**: Stack started via `docker compose up --build` (or local backend + frontend) with `data/raw/track2_earthwatch.zip` ingested via `python -m app.ingestion.seed`.

---

## Minute 0:00 – 0:50 | Data Integrity & Noise/Flare Filtering (Problem 1)
1. Open the dashboard at `http://localhost:3000`.
2. Point out the persistent **Disclaimer Banner**: UAV telemetry is **SIMULATED**, and satellite footprints / spread cones are **simplified operational estimates** unless marked `VERIFIED`.
3. Toggle layers in the bottom bar:
   - Show **Detections** + **Heat Sources**: purple diamonds highlight the 5 persistent industrial flare sites (`STATIONARY_HEAT_SOURCE`), separated from true wildfire clusters (`WILDFIRE_CANDIDATE`) and isolated `NOISE` points.
   - Show **Est. Footprints** (dashed amber/rose) vs **EONET Verified** polygons (solid green).

## Minute 0:50 – 1:45 | Time Playback & Wind-Coupled Spread + ETI (Problem 2)
1. Use the **Time Slider** at the bottom to scrub across `2026-11-27` → `2026-11-30` UTC (or hit Play) to show incident growth and centroid drift.
2. Select the **Kabylie Incident** in the left sidebar:
   - Point out `area_km2`, `total_frp_mw`, snapshot `trend`, and the nested `1h / 3h / 6h` spread cones extending downwind.
   - Show the **Geofence ETI Ranking** table sorted by Estimated Time to Impact and priority (`CRITICAL` / `HIGH`).

## Minute 1:45 – 2:30 | Smart Alert Deduplication (Problem 3)
1. Open the **Alerts** tab in the right drawer.
2. Show the **Sent vs Suppressed** KPI cards and `Dedup Rate %`.
3. Toggle **"Show suppressed duplicate alerts"** to prove repeated unchanged evaluations within the 30-minute cooldown are suppressed with explicit reasons (`unchanged_within_cooldown`), while escalations and new geofence threats fire immediately.

## Minute 2:30 – 3:30 | UAV Feasibility, Wind Triangle & Live Telemetry (Problems 4 & 5)
1. Switch to the **UAV Sim** tab and select `DEPOT-TIZI`.
2. Click the **Chlef / Ouarsenis** incident and click **Check Plan** -> show immediate **`NO_GO`** with human-readable range/RTB reserve reason.
3. Click the **Kabylie** incident and click **Check Plan** -> show **`GO`** (or `PARTIAL`) with boustrophedon scan lanes on the map.
4. Click **Launch Sim** -> watch the simulated UAV marker fly outbound and scan along the waypoints with live WebSocket telemetry (heading, ground speed, headwind/crosswind, battery gauge, coverage %).

## Minute 3:30 – 5:00 | Mid-Mission Event Injection & Autonomous Adaptation (Problem 6)
1. Switch to the **Scenario** tab while the UAV is airborne:
   - Click **Inject Synthetic Flare-Up (+3 Detections)** -> within seconds, the footprint expands, spread cones & ETI update, an `ESCALATION` alert fires, and the UAV logs a **`REROUTE`** decision from its current airborne coordinates.
   - Click **Storm (52 km/h)** (exceeding `max_safe_wind_kmh = 42 km/h`) -> the platform immediately logs **`ABORT_AND_RETURN`**, transitions the UAV phase to `RTB`, and routes it back to `DEPOT-TIZI`.
