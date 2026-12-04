# PostgreSQL and PostGIS

The initial Alembic revision enables PostGIS and applies a frozen SQL schema. A new migration is required for later schema changes. The migration role needs permission to create the extension, or an administrator can install it first. Compose uses a local development owner. Use separate migration and runtime roles before deployment.

| Table | Identity beyond the primary key | Relationships and indexes |
|---|---|---|
| ingestion_runs | One UUID per attempt | Start time index |
| raw_source_records | run_id, position | Run FK, original JSONB and issues |
| thermal_detections | source, detection_id | Acquisition and detection lookup |
| natural_events | source, event_id | Event lookup and category GIN |
| event_geometries | event_fk, fingerprint | Parent FK and observation time |
| environmental_observations | source, grid_id, timestamp | Grid/time and time indexes |
| protected_geofences | source, zone_id | Polygon validity check |
| uav_depots | source, depot_id | Simulated specifications |

All normalized tables have an indexed raw_id FK. Every spatial column has a GiST index. The observation fingerprint includes UTC time and normalized Shapely WKB, allowing distinct shapes at the same instant and suppressing equivalent ring orderings. No missing observation time is invented. Use a suitable projected CRS or geography for future metric distances.

To trace a catalog row, join its raw_id to raw_source_records.id and then join run_id. For example, inspect grid conflicts from a recent import in a private SQL session.

```sql
SELECT r.started_at, a.position, a.payload->>'grid_id' AS grid_id,
       a.payload->>'timestamp' AS original_time, a.issues
FROM raw_source_records AS a
JOIN ingestion_runs AS r USING (run_id)
WHERE r.source_name = 'mentor.grid'
  AND a.outcome = 'duplicate'
  AND jsonb_array_length(a.issues) > 0
ORDER BY r.started_at DESC, a.position
LIMIT 25;
```

Raw history grows on every replay. Budget storage and decide an archival policy with the team. Imports never truncate or reset tables.
