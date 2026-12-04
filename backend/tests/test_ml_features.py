import csv
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.ml.catalog import GridPoint, match_grid
from app.ml.features import Member, extract_thermal
from app.ml.labels import Review, class_support, holdout_inventory, load_reviews

START = datetime(2026, 1, 1, tzinfo=UTC)


def point(i):
    return Member(
        i,
        str(i),
        2 + i * 0.01,
        36 + i * 0.01,
        START + timedelta(hours=i),
        frp=i * 10,
        daynight="D",
        satellite="a",
    )


def test_thermal_end_of_cluster():
    members = [point(i) for i in range(4)]
    members[0] = replace(members[0], confidence_label="high", daynight=None)
    members[1] = replace(members[1], confidence_numeric=0, daynight="N")
    members.append(
        replace(members[-1], key=5, detection_id="5", satellite="b", frp=None)
    )
    f = extract_thermal(members)
    assert f == extract_thermal(list(reversed(members)))
    assert (f.detection_count, f.unique_observation_times, f.duration_hours) == (
        5,
        4,
        3,
    )
    assert (f.mean_frp_mw, f.median_frp_mw, f.max_frp_mw, f.frp_count) == (
        15,
        15,
        30,
        4,
    )
    assert f.std_frp_mw == pytest.approx(125**0.5)
    assert f.mean_numeric_confidence == 0 and f.confidence_high_fraction == 1
    assert (f.day_fraction, f.night_fraction, f.satellite_count) == (0.75, 0.25, 2)
    assert f.bbox_width_km > 0 and f.detections_per_bbox_km2 > 0
    assert f.max_gap_minutes == f.median_gap_minutes == 60
    assert f.change_in_count == 1 and f.change_in_mean_frp_mw == 20
    assert f.later_outside_earlier_bbox_fraction == 1


def test_missing_degenerate_and_antimeridian():
    p = replace(point(0), lon=179.99, daynight=None, satellite=None, frp=None)
    q = replace(p, key=1, detection_id="q", lon=-179.99)
    f = extract_thermal([p, q])
    assert f.bbox_width_km < 3 and abs(f.centroid_lon) == pytest.approx(180)
    assert f.frp_count == 0 and f.max_frp_mw is f.std_frp_mw is None
    assert f.mean_numeric_confidence is f.confidence_high_fraction is None
    assert f.detections_per_bbox_km2 is f.satellite_count is f.day_fraction is None
    assert (
        f.change_in_count
        is f.later_outside_earlier_bbox_fraction
        is f.max_gap_minutes
        is None
    )
    assert (
        extract_thermal(
            [p, q, replace(point(2), time=START + timedelta(days=1))]
        ).change_in_extent_km
        is None
    )


@pytest.mark.parametrize(
    "points",
    [
        [],
        [replace(point(0), lat=91)],
        [point(0), point(0)],
        [replace(point(0), time=START.replace(tzinfo=None))],
    ],
)
def test_invalid_cluster(points):
    with pytest.raises(ValueError):
        extract_thermal(points)


def test_environment_bounds_and_priority():
    p = GridPoint("mentor.grid", "a", START, 4, 36, 0, 270, 2, 0)
    invalid = [
        replace(p, time=START + timedelta(seconds=1)),
        replace(p, time=START - timedelta(hours=3, seconds=1)),
        replace(p, lat=37),
    ]
    missing, ref = match_grid(invalid, 4, 36, START)
    assert ref is None and all(v is None for v in missing.model_dump().values())
    edge = replace(p, time=START - timedelta(hours=3))
    f, ref = match_grid(invalid + [replace(p, lon=4.1), edge], 4, 36, START)
    assert (
        f.wind_speed_kmh,
        f.wind_bearing_deg,
        f.wind_age_hours,
        f.wind_distance_km,
    ) == (0, 270, 3, 0)
    assert f.terrain_slope_deg == 2 and f.fuel_dryness_index == 0
    assert ref["observed_at"] == edge.time.isoformat()


def test_verified_ledger_and_grouped_time_boundary(tmp_path):
    run, *ids = [uuid4() for _ in range(6)]
    path = tmp_path / "review.csv"
    base = dict(
        run_id=run,
        label="wildfire",
        quality="verified",
        evidence_ref="fixture report",
        reviewer="fixture reviewer",
        reviewed_at=START.isoformat(),
    )
    records = [
        dict(base, cluster_id=cid, incident_id=incident, group_id=group)
        for cid, incident, group in zip(
            ids, ["1", "1", "2", "3", "4"], ["A", "A", "A", "B", "C"], strict=True
        )
    ]

    def write(items):
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=Review.model_fields)
            writer.writeheader()
            writer.writerows(items)

    write(records)
    reviews = load_reviews(path, run, set(ids))
    assert class_support(reviews.values())["wildfire"] == {
        "verified_clusters": 5,
        "independent_incidents": 4,
        "independent_groups": 3,
    }
    intervals = {
        str(cid): (START + timedelta(days=i),) * 2
        for cid, i in zip(ids, [0, 1, 3, 0, 2], strict=True)
    }
    counts = holdout_inventory(reviews, intervals, START + timedelta(days=2))
    assert counts["crosses_cutoff"]["wildfire"]["verified_clusters"] == 3
    assert (
        counts["before"]["wildfire"]["verified_clusters"]
        == counts["later"]["wildfire"]["verified_clusters"]
        == 1
    )
    for bad in [
        dict(records[1], quality="weak"),
        dict(records[1], group_id="X"),
        dict(records[1], cluster_id=ids[0]),
        dict(records[1], run_id=uuid4()),
        dict(records[1], evidence_ref=" "),
    ]:
        write([records[0], bad])
        with pytest.raises(ValueError):
            load_reviews(path, run, set(ids))
