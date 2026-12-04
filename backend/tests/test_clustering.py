"""Small known neighborhoods independent of PostGIS and the mentor archive."""

import random
from datetime import UTC, datetime, timedelta, timezone
from math import degrees

import pytest
from pydantic import ValidationError

from app.clustering.algorithm import (
    EARTH_M,
    Parameters,
    Sample,
    center,
    cluster,
    extent,
    summarize,
)

START = datetime(2026, 11, 28, tzinfo=UTC)
P = Parameters(radius_m=100, window_minutes=60, min_samples=3)


def point(
    i: int, meters: float = 0, minutes: float = 0, frp: float | None = None
) -> Sample:
    return Sample(
        i,
        f"d{i}",
        degrees(meters / EARTH_M),
        0,
        START + timedelta(minutes=minutes),
        frp,
    )


def test_close_samples_and_isolated_noise() -> None:
    result = cluster([point(0), point(1, 10, 5), point(2, 20, 6), point(3, 10000)], P)
    assert [result[i].group for i in range(4)] == [1, 1, 1, None]
    assert result[3].role == "noise"


def test_time_matters_even_at_same_location() -> None:
    points = [point(i, minutes=t) for i, t in enumerate([0, 1, 2, 180, 181, 182, 1440])]
    result = cluster(points, P)
    assert [result[i].group for i in range(7)] == [1, 1, 1, 2, 2, 2, None]


def test_space_matters_even_at_same_time() -> None:
    result = cluster(
        [point(i, x) for i, x in enumerate([0, 1, 2, 2000, 2001, 2002])], P
    )
    assert [result[i].group for i in range(6)] == [1, 1, 1, 2, 2, 2]


def test_core_chain_and_initial_noise_reclassified_as_border() -> None:
    # Endpoints are 400 m apart. Interior cores link them in 80 m steps.
    result = cluster([point(i, 80 * i) for i in range(6)], P)
    assert {a.group for a in result.values()} == {1}
    assert [result[i].role for i in range(6)] == [
        "border",
        "core",
        "core",
        "core",
        "core",
        "border",
    ]


def test_shared_border_cannot_bridge_core_components() -> None:
    points = [
        point(i, x) for i, x in enumerate([-185, -180, -175, -95, 0, 95, 175, 180, 185])
    ]
    params = Parameters(radius_m=100, min_samples=4)
    result = cluster(points, params)
    assert (
        result[4].role == "border"
        and result[4].group == result[0].group != result[8].group
    )
    random.Random(42).shuffle(points)
    assert cluster(points, params) == result


def test_inclusive_time_and_distance_with_offsets() -> None:
    offset = timezone(timedelta(hours=2))
    points = [
        point(0),
        point(1, 100, 60),
        Sample(2, "d2", 0, 0, START.astimezone(offset)),
    ]
    assert all(a.role == "core" for a in cluster(points, P).values())
    for outside in (point(1, 100.01, 60), point(1, 100, 60.001)):
        assert all(
            a.role == "noise"
            for a in cluster([points[0], outside, points[2]], P).values()
        )


def test_antimeridian_and_high_latitude() -> None:
    points = [
        Sample(i, str(i), x, 89, START) for i, x in enumerate([179.99, -179.99, 180])
    ]
    assert all(a.role == "core" for a in cluster(points, P).values())
    assert extent(points) == (179.99, 89, -179.99, 89)
    assert abs(center(points)[0]) == pytest.approx(180)


def test_skips_bad_input_and_distinguishes_noise() -> None:
    points = [
        Sample(0, "a", 181, 0, START),
        Sample(1, "b", 0, 91, START),
        Sample(2, "c", float("nan"), 0, START),
        Sample(3, "d", 0, 0, START.replace(tzinfo=None)),
        point(4),
    ]
    result = cluster(points, P)
    assert all(result[i].role == "skipped" and result[i].reason for i in range(4))
    assert result[4].role == "noise"
    assert cluster([], P) == {}


def test_summary_missing_power_and_time_span() -> None:
    summary = summarize(
        [point(0), point(1, minutes=15, frp=0), point(2, minutes=60, frp=12)]
    )
    assert (summary["frp_count"], summary["mean_frp_mw"], summary["max_frp_mw"]) == (
        2,
        6,
        12,
    )
    assert summary["duration_seconds"] == 3600
    missing = summarize([point(0), point(1)])
    assert missing["mean_frp_mw"] is missing["max_frp_mw"] is None


@pytest.mark.parametrize(
    "bad",
    [
        dict(radius_m=float("nan")),
        dict(radius_m=-1),
        dict(window_minutes=0),
        dict(min_samples=1),
    ],
)
def test_parameter_validation(bad: dict) -> None:
    with pytest.raises(ValidationError):
        Parameters(**bad)
