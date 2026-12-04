# Data dictionary

All fields are required unless marked nullable. Text is trimmed. Numbers are finite double precision values. Times are PostgreSQL timestamptz instants returned in UTC. ISO 8601 offsets and Z are honored. Zone-free ISO, space-separated times and YYYY/MM/DD HH:MM:SS are assumed UTC. ISO dates imply midnight. Pure numeric inputs are Unix seconds, including fractions. Ambiguous day/month strings, impossible dates and epoch milliseconds outside the supported date range are rejected. Verify the UTC assumption with the mentor.

All geom fields use WGS 84, SRID 4326, and appear as geometry in the API. Coordinates are two-dimensional decimal degrees in longitude [−180,180], latitude [−90,90] order. No automatic guessing or swapping. Polygon rings must close explicitly, have at least four positions and pass topology checks. Holes are preserved.

## Common normalized fields

| Field | Type | Origin and meaning |
|---|---|---|
| id | integer | Internal generated primary key, omitted from catalog responses |
| raw_id | UUID | Link to the first contributing raw record for this row |
| created_at | timestamp | Database insertion transaction time, internal |
| source | text | Adapter namespace, inherited from parent for event geometries |

## Thermal detections

| Field | Type | Origin and meaning |
|---|---|---|
| detection_id | text | Source detection_id or live FIRMS deterministic fallback |
| geom | Point | longitude, latitude |
| acq_time | timestamp | Acquisition time from acq_time or live date and HHMM |
| frp_mw | number, nullable | frp_mw or live frp, nonnegative fire radiative power in MW |
| confidence_numeric | number, nullable | Numeric confidence in source units, accepted interval 0–100 |
| confidence_label | text, nullable | Categorical confidence, low, nominal or high |
| satellite | text, nullable | Source satellite identifier, UNKNOWN becomes null |
| daynight | text, nullable | Uppercase D or N from daynight |

Confidence labels accept case-insensitive full names and L/N/H. At most one representation is populated. Numeric values retain the source scale. No cross-sensor probability or label-to-percentage conversion is implied. Original confidence remains in payload.confidence. Blank, invalid or out-of-range optional fields, including negative FRP sentinels, become null with warnings. Missing identity, location or time rejects the detection.

## Industrial heat-source reference rows

| Field | Type | Origin and meaning |
|---|---|---|
| source_id | text | Stable location identifier from the reference provider |
| geom | Point | WGS 84 source location |
| source_type | text | Reference category; gas_flare for the World Bank adapter |
| active_years | JSONB array | Years with a source report |
| annual_data | JSONB object | Source-reported annual volume and descriptive fields, indexed by year |
| source_url, release, attribution | text | Dataset provenance exposed to clients |

The flare layer is separate from thermal detections. A nearest flare or a small distance never establishes that a satellite observation is non-wildfire or industrial.

## Natural events and observations

| Field | Type | Origin and meaning |
|---|---|---|
| event_id | text | Event id |
| title | text | Event title |
| categories | JSONB array | Nonempty categories with required text id and title. Extra keys retained internally |
| event_fk | integer | Internal natural_events.id, exposed through nested observations |
| observed_at | timestamp | geometry[].date |
| geom | Point or Polygon | geometry[].type and coordinates, already longitude first |
| fingerprint | text | Internal SHA-256 of UTC time and canonical geometry bytes |

An invalid observation is skipped with its array index recorded. At least one valid dated observation is required. The original geometry array remains intact in raw storage.

## Environmental observations

| Field | Type | Origin and meaning |
|---|---|---|
| grid_id | text | Source grid_id |
| geom | Point | lon, lat |
| timestamp | timestamp | Source timestamp |
| wind_speed_kmh | number | Same-named field, km/h, nonnegative |
| wind_bearing_deg | number | Same-named field, degrees 0–360, 360 normalized to 0. Direction convention unverified |
| terrain_slope_deg | number | Same-named field, unsigned degrees 0–90 |
| fuel_dryness_index | number | Same-named dimensionless index 0–1 |

These bounds are ingestion assumptions for this feed. Revisit them for signed slopes or differently scaled products.

## Protected geofences and simulated depots

| Field | Type | Origin and meaning |
|---|---|---|
| zone_id | text | Protected zone identifier |
| name | text | Supplied zone or depot name |
| category, priority | text | Source protected-zone labels, no severity conversion |
| geom (zone) | Polygon | Mentor polygon is a single latitude-first ring, inferred from named Algerian sites and nearby depots. Reverse each pair once |
| depot_id | text | Depot identifier |
| geom (depot) | Point | lon, lat |
| uav_model | text | Simulated aircraft model |
| max_battery_min | number | Same-named positive endurance in minutes |
| cruise_airspeed_kmh | number | Same-named positive airspeed in km/h |
| sensor_swath_m | number | Same-named positive width in metres |
| max_safe_wind_kmh | number | Same-named nonnegative wind limit in km/h |
| mandatory_rtb_reserve_pct | number | Same-named return reserve in percent, 0–100 |

## Audit fields

Run fields are run_id (generated UUID), source_name, source_type and source_file (adapter text), started_at and nullable completed_at (timestamps), status (running, completed or failed), integer total_records, accepted_records, rejected_records, duplicate_records, warning_count and error_count, and summary (JSONB reasons, private metadata or failure details).

Raw fields are id (generated UUID), run_id (UUID foreign key), position (one-based logical record integer), kind (text), payload (original parsed JSONB value), outcome (accepted, duplicate or rejected) and issues (JSONB list of messages). A CSV record position excludes the header and blank lines.
