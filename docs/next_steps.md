# Engineering backlog

## Completed foundation

Local archive and file ingestion, optional HTTP adapters with mocked tests, raw provenance, validation reports, spatial storage, migrations and read-only catalog routes are implemented. Mentor replay and native PostGIS persistence have been exercised. Verify the Linux Compose build in CI and validate remote responses separately before relying on live feeds.

## Next task

The first [spatiotemporal DBSCAN implementation](clustering.md) is complete. Review its largest groups for merged episodes, compare shorter windows and label evaluation examples with the mentor. Candidate membership does not establish a wildfire.

Resolve the 227 grid timestamp collisions with the mentor. Compare paired raw timestamps, expected hourly coverage, time-zone conventions and measurement differences. Confirm wind bearing convention and geofence coordinate order. Record the decision, add regression fixtures and design an explicit versioned correction migration if needed. Replaying alone preserves existing normalized winners.

## Later investigations

1. Establish labeled evaluation cases for persistent industrial heat, benign detections and real incidents. Compare alternatives against the DBSCAN baseline. Measure false merges and splits. Track changing membership and operational footprints separately from observations.
2. Evaluate wind direction, terrain and dryness against held-out incident evolution. Compare simple baselines for one, three and six hours. Publish uncertainty, data gaps and model version with each estimate.
3. Test Shapely and PostGIS intersections, boundary contact and earliest estimated time to impact for protected zones. Preserve spatial confidence and unknown outcomes.
4. Design an alert history keyed by incident and zone. Replay state changes, severity changes and new intersections to measure duplicate and missed alerts.
5. Keep depot selection, coverage, wind limits, battery reserve, return constraints and telemetry playback in a simulation boundary. No hardware integration is planned.
6. Consider human-reviewed explanations, anomaly triage and specialized analysis tools after deterministic calculations have evaluation coverage. Require evidence links. AI must never fabricate observations or replace validated calculations.
