# Mentor archive validation

Verified locally on 4 December 2026 using Python 3.12, PostgreSQL 16.16 and PostGIS 3.7. The four extracted files matched their archive members byte for byte. Archive SHA-256 was `21cfc4862dc0c867b1a1949b0920a27336d63b8b13e44657d59853395af7c6aa`.

| Input | Read | New | Duplicate keys | Rejected |
|---|---:|---:|---:|---:|
| Thermal detections | 15,205 | 15,000 | 200 | 5 |
| Natural events | 5,000 | 5,000 | 0 | 0 |
| Wind and terrain | 6,000 | 5,773 | 227 | 0 |
| Protected zones | 4 | 4 | 0 | 0 |
| Simulated depots | 2 | 2 | 0 | 0 |
| Total | 26,211 | 25,779 | 427 | 5 |

Events additionally produced 5,000 observation rows, comprising 3,789 points and 1,211 polygons. A second complete import added zero normalized rows. It classified 26,206 records as duplicates and rejected the same five records. Across both passes, 52,422 raw attempts remained available.

## Findings

- All 200 repeated detection IDs had identical payloads. Five corrupt rows had impossible latitude and longitude plus BAD_TS. They remain in raw storage.
- Of 15,000 normalized detections, 2,103 lack at least one optional value. Null counts overlap. FRP is missing on 235, confidence on 602, satellite on 1,008 and day/night on 1,021. Across valid input attempts including duplicates there were 2,872 field warnings, including 117 blank and 124 negative FRP readings.
- **All 227 grid collisions have different measurements.** Each pair contains one epoch value and one formatted timestamp that resolve to the same instant under the UTC rule. The first valid row is provisional. Both payloads survive. Do not average them or infer a time correction without mentor confirmation.
- The initial audit identified duplicates. Conflict-specific warnings and combined coordinate/time errors were added before replay. The replay reports explicitly flag the 227 conflicts, giving 3,099 warnings across all sources with the current rules.

Share this aggregate report with the team. Local per-run JSON files contain exceptional positions and reasons. Check permissions before sharing source-derived details.
