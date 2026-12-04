# Training-readiness audit · 4 December 2026

**Supervised training is blocked.** The mentor snapshot has 14 candidate clusters, zero verified cluster labels and zero identifiable, independently labelled incidents. There is no basis for a train/test evaluation. All 14 class values are null.

| Proposed incident class | Verified clusters | Independent verified incidents | Evidence still needed |
|---|---:|---:|---|
| Wildfire | 0 | 0 | A dated fire-service incident or reviewed fire perimeter with a defensible link to the member observations |
| Agricultural burn | 0 | 0 | A field or agency record confirming that a burn took place on the parcel during the observed period |
| Industrial heat | 0 | 0 | A geolocated operating facility and documented activity capable of explaining the heat at that time |
| Other non-fire | 0 | 0 | An independently established alternative cause with location, time and case-specific evidence |

The local database contained the four normalized mentor sources and ingestion history but predated the cluster tables. We replayed the supplied files with the repository's ingestion and clustering code in a separate database. Source hashes matched the local import history. The replay reproduced run `22171789-a4ca-5ca6-89e2-bc33904ee5c9`, including 15,000 input detections, 11,808 assigned detections and 3,192 noise detections. The audit read the saved assignments in a read-only transaction. Noise and unmatched candidates each have unknown cause.

## Cluster quality

Observations in the candidates span 26 November at 23:13:04 UTC through 30 November at 23:59:56 UTC, 2026. Ten candidates span more than 24 hours. The three largest account for 8,608 of the 11,808 assigned detections (72.9%). Thirteen candidates each have one known satellite. This narrow period, concentration and repeated coverage of the same sites limit independence and seasonal diversity.

| Candidate ID prefix | Detections | Duration, hours | Observed span, at least km | Review priority |
|---|---:|---:|---:|---|
| 9391f22c | 4,059 | 96.78 | 27.10 | 4,030 distinct timestamps and three satellites in a box measuring 20.0 × 21.7 km. Mean FRP 110.88 MW, maximum 421.72 MW. Review for merged episodes. |
| 40843120 | 2,756 | 71.98 | 15.12 | Long spatial chain. Some members intersect one protected polygon. |
| 71c505fc | 1,793 | 48.28 | 12.25 | Long spatial chain across several days. |

The spatial flag compares a measured member-to-member span with three times the run's link radius. We estimate a lower bound on diameter with two farthest-point sweeps. The temporal flag compares duration with three times the time window. At 1,500 m and 60 minutes these screens flag three and 14 candidates respectively. Each flag identifies a chain for inspection. The per-candidate CSV includes full IDs, UTC endpoints, bounding coordinates, extents, densities, counts, FRP and both flags for all 14 rows.

At a single recurring site, three candidates contain 387, 231 and 27 detections. Gaps of approximately 64 and 73 minutes separated the groups. A reviewer should examine these sequences together and assess the large candidates against dated independent evidence. Compare false merges and false splits on reviewed examples using the saved baseline and an isolated run around 1,250 m and 40–50 minutes. The tighter parameters already tried produced many small fragments. [Clustering evidence and sensitivity runs](clustering.md)

## Label provenance

The file `eonet_curated_events_5000.json` identifies itself as a curated hazard feed and was imported locally as `mentor.eonet`. Its 5,000 events have 3,789 point and 1,211 polygon observations. Category counts are 1,288 wildfires, 1,275 floods, 1,225 severe storms and 1,212 dust/haze. The file contains event IDs, categories, titles and dated geometries. It supplies neither independent field confirmation nor a cluster-to-incident crosswalk. Detection ID patterns and geofence names carry no reviewed class assignment.

We compared each dated event geometry with real cluster members. The same member must be within **5 km** of the point or polygon and within **6 hours** of the event observation, inclusive. **Zero matches** met both tests. A separate PostGIS query confirmed the zero count. These provisional bounds control which leads enter the review queue. Under different bounds any additional match would still require verification.

On data with matches, the audit retains every eligible event geometry, its category list, observation fingerprint and timestamp, the source event ID, the closest qualifying detection, distance, signed time difference (event minus detection), method and weak status. Equal-distance ties favor closer observation times, then detection ID. Only a wildfire-only category set yields a weak wildfire suggestion. Other categories remain contextual. All catalog evidence, including later event observations, stays outside the predictor fields.

## Feature coverage at the last observation

| Feature group | Availability | Interpretation |
|---|---|---|
| Thermal, spatial and temporal | 14/14 | Counts, FRP, categorical confidence, day/night, known satellites, centroid, dimensions, density, centroid distance and gap summaries. Numeric confidence exists for just 1/14. |
| Observation changes | 14/14 | Both halves have sufficient distinct timestamps for the observed count, mean FRP, extent and footprint comparisons. Sensor revisit patterns can drive these changes. |
| Wind, slope and fuel dryness | 0/14 | Of 5,773 grid keys, 227 have conflicting raw records and are excluded. Even including those keys, the closest contemporaneous grid point to any candidate center is 25.34 km away. |
| Protected geofences | 14/14 | One candidate overlaps one of the four supplied polygons. Coverage refers only to this inventory. Its three forest polygons and one hospital/town polygon give limited local context. |
| Land cover, vegetation, industry, settlements, roads and water | 0/14 for each | Six missing layers have nullable schema fields. Proposed sources, coverage, licenses and PostGIS import methods are in the [geographic data inventory](ml-geography.md). |

## Data required before evaluating a model

1. Resolve candidate boundaries against independent evidence. Record a stable incident ID for each resolved case. Candidates that combine distinct incidents stay out of the verified ledger until reviewed membership is available in a separate version. Gather affirmative evidence for each non-wildfire class. Using FRP, location, recurrence or land cover alone to assign a label would make a later evaluation circular.
2. Collect cases across different sites, regions, seasons and sensor regimes for every target class, including hard-to-distinguish cases. Retain dates, footprints, collection method, reviewer, evidence reference, adjudication date and uncertainty. Keep ambiguous records in a review queue. Count distinct incidents and the number of independent site/episode groups for each class.
3. Define the evaluation precision and future-use scenario before choosing sample sizes. For example, estimating per-class recall to roughly ±10 percentage points at 95% confidence takes about **97 independent held-out incidents per class** under a simple worst-case binomial approximation, `ceil(1.96² × 0.25 / 0.10²)`. This is an illustrative test-cohort budget. Repeated sites, stratification and narrower precision can increase it. Additional independent development incidents are required for each class, with their number informed by coverage and, in a later authorized training phase, learning curves. [NIST proportion sample-size method](https://www.itl.nist.gov/div898/handbook/prc/section2/old.prc272.htm)
4. Freeze one cluster snapshot, group related candidates, and reserve whole later groups as the holdout. Repeated visits to a facility, alternate clusterings of the same detections and neighboring episodes with unresolved independence share a group or are excluded. For geographic generalization, reserve whole sites or regions. Fit any imputation, feature selection and preprocessing only on development data. Evaluate one outcome per incident or account explicitly for incident grouping.

## Reproduce the export

Use a backend image that includes this checkout, a revision-0002 database, and an existing clustering run. For the verified mentor snapshot, run the following from the repository root. On an empty scratch database the existing mentor import and clustering commands can recreate the baseline. The audit itself only reads.

```sh
docker compose build api
docker compose run --rm --no-deps api python -m app.cli ml-audit --run-id 22171789-a4ca-5ca6-89e2-bc33904ee5c9
```

To reproduce from the four mentor files when the application database lacks this run, use a new database on the local Compose server. These PowerShell commands use the image from the build above and put the scratch ingestion reports inside the one-off container. The first command generates a fresh database name on each replay.

```powershell
$auditDb = 'earthwatch_ml_audit_' + [guid]::NewGuid().ToString('N')
docker compose exec -T db createdb -U earthwatch $auditDb
if ($LASTEXITCODE -ne 0) { throw 'Could not create a fresh audit database' }
docker compose run --rm --no-deps -e "POSTGRES_DB=$auditDb" -e REPORT_DIR=/tmp/mentor-replay api sh -ec 'alembic upgrade head && python -m app.cli mentor && python -m app.cli cluster'
if ($LASTEXITCODE -ne 0) { throw 'Mentor replay failed' }
docker compose run --rm --no-deps -e "POSTGRES_DB=$auditDb" api python -m app.cli ml-audit --run-id 22171789-a4ca-5ca6-89e2-bc33904ee5c9
```

The local output for this audit is `data/reports/ml/cluster-close-v1-9e22cb75530b92aa/`. The manifest records the run, clustering parameters, input file hashes where supplied, catalog inventory and matching limits. The dataset version hashes the schema, features, annotations, evidence, provenance and audit results. An identical replay verifies the existing output bytes. A changed snapshot or changed content gets a separate directory. Source-derived reports stay local under the repository's existing ignore rules.

| Artifact | Contents |
|---|---|
| `readiness.json` | Decision, class and group counts, missingness by feature, EONET coverage and collection requirements |
| `cluster-quality.csv` | One review row per candidate, ordered by size |
| `features.jsonl` | One row per candidate with schema and dataset versions, observation cutoff, feature values, geographic context, missing fields, grid reference and a separate annotation object |
| `eonet-matches.jsonl` | One row per possible cluster-to-event-geometry match. An empty file means zero qualifying matches. |
| `schema.json`, `manifest.json` | Machine-readable field types, predictor allowlist and snapshot provenance |

### Measurement conventions

- Use only the `features` object and the schema's explicit predictor allowlist for later development. IDs, timestamps, review fields, event matches and source references serve as metadata. The undated geofences stay in `geography`. The prediction horizon for these features is the close of a completed candidate, after its members are known. An early-warning study would need fresh features computed on a truncated observation stream and an operational availability cutoff.
- FRP statistics use observed values in MW, retaining measured zeros. The population standard deviation requires two measurements. Proportions use known values of the same representation as their denominator. Categorical and numeric confidence are summarized separately in native units. Counts show partial coverage. Missing values are JSON null with a per-row `missing_fields` list.
- The centroid is the clustering algorithm's spherical mean. Box width uses the shortest enclosing longitude interval at middle latitude, height uses the latitude span, and the diagonal and density use these approximate local dimensions. A zero-area box has null density. Density describes sampling intensity per box km². Antimeridian-crossing boxes have west greater than east.
- Temporal gaps use distinct UTC instants. Observed calendar days and gaps of at least 30 minutes describe persistence and revisits. The two equal-duration halves each need at least two distinct instants for evolution measures. Changes are late minus early. The outside fraction counts later detections beyond the early bounding box. These measurements describe intermittent sampling and cannot establish continuous heat or fire spread.
- The closest valid grid point within **25 km** of the spherical centroid and **0–3 hours before** the last detection supplies wind, slope and dryness. Ties favor the newest reading, then source and grid ID. All grid keys with differing original payloads at the same normalized source, grid ID and instant are excluded. The wind bearing convention remains unconfirmed. For geofences, PostGIS measures the shortest geodesic distance from actual member points to each supplied polygon. Zero distance includes boundary contact. An empty zone catalog yields nulls.

### Independent review ledger and time split

An optional private CSV can be passed using `--verified-reviews PATH`. Each entry asserts an independently adjudicated cluster-to-incident association for the pinned run. The reviewer is responsible for checking the underlying evidence. Use a stable incident identifier across fragments and a shared `group_id` across related incidents at a recurring site. Evidence references should resolve to the dated record or review packet. The verified class vocabulary is the four values shown in the feature package's `IncidentClass`.

```csv
run_id,cluster_id,incident_id,group_id,label,quality,evidence_ref,reviewer,reviewed_at
```

Use `verified` for quality and an offset-aware timestamp for review time. The loader rejects duplicate cluster reviews, inconsistent class/group assignments to one incident, references outside the selected snapshot and incomplete evidence fields. The unreviewed mentor run uses no ledger.

The optional `--holdout-from` takes an offset-aware timestamp and reports per-class counts for the proposed chronological split. A group ending strictly before the boundary goes on the earlier side. A group starting at or after it goes on the later side. All rows of a group that straddles the boundary are withheld from both sides. The audit exports support counts only. At most 14 independent groups, an absent class, or an empty class on either side of a proposed holdout blocks evaluation. Larger counts still require human review of diversity, requested precision and shared evidence. This phase produced no training or testing partition.
