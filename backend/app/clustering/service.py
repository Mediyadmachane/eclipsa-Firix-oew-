"""Build one immutable, source-specific result in the caller's transaction."""

import json
from collections import Counter, defaultdict
from hashlib import sha256
from statistics import median
from uuid import UUID

from geoalchemy2.shape import from_shape
from shapely.geometry import Point
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import Candidate, ClusterAssignment, ClusterRun, Detection

from .algorithm import VERSION, Parameters, Sample, center, cluster, identity, summarize


def load_samples(db: Session, source: str) -> list[Sample]:
    """Use one SELECT so concurrent imports cannot split the input snapshot."""
    d = Detection
    stmt = select(
        d.id, d.detection_id, func.ST_X(d.geom), func.ST_Y(d.geom), d.acq_time, d.frp_mw
    ).where(d.source == source)
    return sorted(
        (Sample(*row) for row in db.execute(stmt)), key=lambda p: p.detection_id
    )


def snapshot_id(source: str, params: Parameters, points: list[Sample]) -> UUID:
    """Hash ordered normalized values, independent of database-generated row IDs."""
    digest = sha256(
        json.dumps([VERSION, source, params.model_dump()], sort_keys=True).encode()
    )
    for p in points:
        stamp = p.utc if p.time.utcoffset() is not None else p.time
        digest.update(
            json.dumps(
                [p.detection_id, p.lon, p.lat, stamp.isoformat(), p.frp]
            ).encode()
        )
    return UUID(bytes=digest.digest()[:16], version=5)


def distribution(values: list[float], edges: list[int]) -> dict:
    """Report half-open bins, including empty bins, and robust descriptive statistics."""
    bins = {f"{a}–<{b}": 0 for a, b in zip(edges, edges[1:])}
    bins[f"{edges[-1]}+"] = 0
    for value in values:
        for a, b in zip(edges, edges[1:]):
            if value < b:
                bins[f"{a}–<{b}"] += 1
                break
        else:
            bins[f"{edges[-1]}+"] += 1
    return dict(
        min=min(values, default=None),
        median=median(values) if values else None,
        max=max(values, default=None),
        bins=bins,
    )


def execute(db: Session, source: str, params: Parameters) -> tuple[ClusterRun, bool]:
    """Return the result and whether it was reused. Commit only after all links exist."""
    points = load_samples(db, source)
    if not points:
        raise ValueError("No normalized detections for this source")
    run_id = snapshot_id(source, params, points)
    if existing := db.get(ClusterRun, run_id):
        return existing, True

    assignments = cluster(points, params)
    groups: dict[int, list[Sample]] = defaultdict(list)
    for p in points:
        group = assignments[p.key].group
        if group is not None:
            groups[group].append(p)
    ids = {group: identity(source, members) for group, members in groups.items()}
    candidates = [
        dict(
            run_id=run_id,
            cluster_id=ids[group],
            geom=from_shape(Point(center(members)), srid=4326, extended=True),
            **summarize(members),
        )
        for group, members in groups.items()
    ]
    counts = Counter(a.role for a in assignments.values())
    summary = dict(
        input_count=len(points),
        clustered_count=counts["core"] + counts["border"],
        core_count=counts["core"],
        border_count=counts["border"],
        noise_count=counts["noise"],
        skipped_count=counts["skipped"],
        skip_reasons=dict(Counter(a.reason for a in assignments.values() if a.reason)),
        cluster_count=len(groups),
        sizes=distribution(
            [c["detection_count"] for c in candidates], [1, 10, 25, 100, 500]
        ),
        duration_minutes=distribution(
            [c["duration_seconds"] / 60 for c in candidates],
            [0, 30, 60, 180, 360, 1440],
        ),
    )
    # Concurrent identical runs converge on the same primary key. The loser waits
    # for the winning transaction and reads its complete result.
    stmt = (
        insert(ClusterRun)
        .values(
            run_id=run_id,
            source=source,
            algorithm=VERSION,
            parameters=params.model_dump(),
            summary=summary,
        )
        .on_conflict_do_nothing()
        .returning(ClusterRun)
    )
    run = db.scalar(stmt)
    if run is None:
        return db.get_one(ClusterRun, run_id), True
    if candidates:
        db.execute(Candidate.__table__.insert(), candidates)
    db.execute(
        ClusterAssignment.__table__.insert(),
        [
            dict(
                run_id=run_id,
                detection_fk=key,
                cluster_id=ids[a.group] if a.group is not None else None,
                role=a.role,
                reason=a.reason,
            )
            for key, a in assignments.items()
        ],
    )
    return run, False
