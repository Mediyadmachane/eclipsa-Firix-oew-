# Candidate thermal clusters

A candidate groups related satellite observations. A hot site can persist for days for many reasons. Membership alone provides no evidence about ignition, cause, damage or a fire perimeter.

## Run locally

After importing detections, run these commands from the repository root in PowerShell with the native database running.

```powershell
cd backend
..\.venv\Scripts\alembic upgrade head
..\.venv\Scripts\python -m app.cli cluster --source mentor.firms --radius-m 1500 --window-minutes 60 --min-samples 5
```

For Docker, rebuild from the repository root and run the same command inside the API container.

```sh
docker compose up -d --build
docker compose exec api python -m app.cli cluster
```

The command defaults to mentor.firms. It reads every normalized detection in that source, including observations with missing FRP or confidence. It prints the run ID, parameters, counts, distributions and whether the result was reused. Run it again after ingestion. There is no automatic job and no HTTP write endpoint. See the [read API](api.md).

## How a group forms

| Parameter | Default | Meaning |
|---|---:|---|
| radius_m | 1,500 m | Maximum great-circle distance between direct neighbors, inclusive |
| window_minutes | 60 min | Maximum absolute difference between acquisition instants, inclusive |
| min_samples | 5 | A core observation needs itself and at least four other neighbors satisfying both limits |

These are initial tuning choices for the four-day mentor feed. A kilometre-scale radius allows nearby satellite samples to connect, an hour separates isolated revisits, and five samples require more support than a pair. None is a scientifically validated wildfire threshold. The CLI accepts radii from 1 to 1,000,000 m, integer windows from 1 to 10,080 minutes and integer minimum counts from 2 to 100,000.

### Time matters

Ingestion already normalizes the mentor timestamp formats. The algorithm compares timezone-aware instants in UTC and rejects naive times from clustering. A 61-minute gap prevents a direct link even at identical coordinates. A continuous sequence of shorter gaps can still span days. The duration is the difference between the first and last observations. It does not imply uninterrupted heat.

### Density matters

DBSCAN starts at a core observation and expands through neighboring cores until none remain. A nearby non-core observation can join as a border member, including one initially considered noise. It cannot extend the group. A border shared by two components goes to the first component visited in sorted source detection ID order. Each detection gets exactly one role per run. Noise has no cluster. Invalid coordinates or timezone-free times are skipped with a reason.

For example, six observations spaced 80 m apart at the same time form one group with a 100 m radius and minimum of three. The four interiors are cores and the two ends are borders. The ends are 400 m apart. The test suite also covers a shared border that must not join two dense groups.

### No wildfire labels

Only the term **candidate thermal cluster** is exposed. The center is the mean direction of unit vectors, with the first member by ID as a fallback for a cancelling mean. The box describes observed coordinate limits. Neither shape defines a hazard boundary. FRP summaries use available finite MW values, preserve zero, and return null when none are available. Detection IDs remain linked to their source.

## Geometry and performance

The algorithm converts WGS 84 longitude and latitude to unit vectors. For mean Earth radius R = 6,371,008.8 m, a spherical distance limit r corresponds to a straight chord of length 2 sin(r / (2R)). Comparing chords gives the same spherical neighbor rule as Haversine. A rounding allowance of about six nanometres protects inclusive boundaries. This approximation ignores Earth’s ellipsoidal flattening. It handles polar regions and the antimeridian without a special distance branch.

Three vector coordinates and UTC time form a four-dimensional lookup grid. Only the current and adjacent cells need inspection. Both the chord and time conditions are then checked for every proposed neighbor. Buckets accelerate lookup and never decide membership. The implementation uses the standard library and existing project dependencies. It holds a source in memory, computes neighborhoods on demand and can still take quadratic time for extremely dense inputs.

## Repeatability and refresh

One database read captures the source snapshot. The run ID derives from the algorithm version, source, parameters and sorted normalized detection identifiers, coordinates, times and FRP values. Identical runs reuse the same rows, including concurrent requests. Changed inputs or settings produce another snapshot in a single transaction. Prior results stay queryable by run ID. Reusing an older run keeps its original creation time. Pin run_id when paging or comparing parameters.

A cluster ID is stable for a given source and set of member detection IDs. Membership changes yield a new ID. There is no incident tracking across snapshots. Original records and ingestion remain unchanged. Bump the algorithm version when changing clustering semantics. Historical summaries are frozen, while member links refer to the existing normalized records.

## Mentor validation, 4 December 2026

Run `22171789-a4ca-5ca6-89e2-bc33904ee5c9` used the defaults above and algorithm spherical-dbscan-v1. The [import report](validation_report.md) explains why 15,000 normalized detections entered from 15,205 CSV rows. The five corrupt records and 200 repeated IDs were already accounted for at ingestion.

| Result | Count |
|---|---:|
| Input | 15,000 |
| Assigned to a candidate | 11,808 (78.72%) |
| Core | 11,334 |
| Border | 474 |
| Noise | 3,192 (21.28%) |
| Invalid or skipped during clustering | 0 |
| Candidate clusters | 14 |

The second execution reused the same run. A fresh computation matched every stored assignment. An independent check used PostGIS geography ST_DWithin with spherical distance, the same inclusive time window and a graph traversal over core neighbors. All roles and memberships satisfied the rules. The graph contained exactly 14 connected core components. This validates grouping mechanics. There are no ground-truth incident labels in this check.

| Members per candidate | Candidates | First-to-last duration | Candidates |
|---|---:|---|---:|
| Below 25 | 0 | Under 3 h | 0 |
| 25–99 | 4 | 3 to under 6 h | 1 |
| 100–499 | 4 | 6 to under 24 h | 3 |
| 500 or more | 6 | At least 24 h | 10 |

Sizes ranged from 27 to 4,059, with median 384. Durations ranged from 3 h 28 min 32 s to 96 h 46 min 52 s, with median 50 h 7 min 3 s.

### Sample inspection

All dates below are November 2026 in UTC. Centers are longitude first. IDs are abbreviated for reading.

| ID prefix | Members | Center | First to last |
|---|---:|---|---|
| 9391f22c | 4,059 | 4.2266, 36.6617 | 26th 23:13:04 to 30th 23:59:56 |
| be47d4ca | 387 | −0.3120, 35.8450 | 27th 00:05:00 to 29th 06:04:25 |
| 907035b8 | 231 | −0.3120, 35.8450 | 29th 07:08:26 to 30th 19:11:30 |
| d6ee38c8 | 27 | −0.3119, 35.8450 | 30th 20:24:25 to 30th 23:52:57 |

The last three occupy nearly the same location. The first gap is 64 min 1 s and the second is 72 min 55 s. Neither can be bridged under the one-hour rule. In contrast, the largest candidate spans longitude 4.11489–4.33904 and latitude 36.56448–36.75977. Its 3,780 connected cores explain how it can extend well beyond 1.5 km. Review whether that long chain combines distinct episodes.

### Sensitivity and next decision

These comparison runs were computed in memory on the same detections. Minimum samples stayed at five. The saved default snapshot was unchanged.

| Radius | Window | Candidates | Clustered | Noise | Largest | Groups below 10 |
|---:|---:|---:|---:|---:|---:|---:|
| 1,500 m | 60 min | 14 | 11,808 | 3,192 | 4,059 | 0 |
| 1,000 m | 60 min | 22 | 11,094 | 3,906 | 3,600 | 8 |
| 1,500 m | 30 min | 144 | 11,380 | 3,620 | 3,833 | 36 |
| 1,000 m | 30 min | 193 | 9,881 | 5,119 | 1,528 | 69 |

The three largest default groups contain 8,608 observations. Tightening both limits reduces the largest group substantially but creates many small groups and more noise. Review the largest chains and repeated sites with a mentor. Try intermediate windows of 40–50 minutes and radii around 1,250 m against reviewed examples. Track false merges and splits before choosing operational settings. Noise simply means insufficient support under the current settings.
