"""Independently audit mentor DBSCAN assignments with PostGIS spherical geography."""

from collections import defaultdict
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.clustering.algorithm import Parameters
from app.clustering.service import execute
from app.core.config import settings
from app.ingestion.service import ingest
from app.ingestion.sources import mentor


def test_mentor_neighborhoods(db: Session, tmp_path: Path) -> None:
    cfg = settings().model_copy(update={"report_dir": tmp_path})
    source = next(a for a in mentor(cfg.data_dir) if a.layout == "detection")
    if not any(
        (cfg.data_dir / name).exists()
        for name in ("track2_earthwatch.zip", source.filename)
    ):
        pytest.skip("Mentor thermal file unavailable")
    imported = ingest(db, source, cfg)
    assert imported.status == "completed"
    params = Parameters()
    run, reused = execute(db, source.name, params)
    assert not reused
    db.commit()
    assert execute(db, source.name, params)[1]

    # Only this disposable test database receives the temporary geography index.
    db.execute(
        text("""
        CREATE TEMP TABLE audit_points ON COMMIT DROP AS
        SELECT d.id, d.acq_time AS t, d.geom::geography AS g, a.role, a.cluster_id
        FROM thermal_detections d JOIN cluster_assignments a ON a.detection_fk=d.id
        WHERE a.run_id=:run AND a.role <> 'skipped'
    """),
        {"run": run.run_id},
    )
    db.execute(text("CREATE INDEX ON audit_points USING gist(g)"))
    db.execute(text("ANALYZE audit_points"))
    assigned = {
        i: (role, cid)
        for i, role, cid in db.execute(
            text("SELECT id,role,cluster_id FROM audit_points")
        )
    }
    assert len(assigned) == imported.accepted_records
    edges: dict[int, set[int]] = defaultdict(set)
    pairs = text("""
        SELECT a.id,b.id FROM audit_points a JOIN audit_points b
        ON b.id >= a.id
        AND abs(extract(epoch FROM b.t-a.t)) <= :seconds
        AND ST_DWithin(a.g,b.g,:meters,false)
    """)
    for i, j in db.execute(
        pairs, {"seconds": params.window_minutes * 60, "meters": params.radius_m}
    ):
        edges[i].add(j)
        edges[j].add(i)

    cores = {
        i for i, neighbors in edges.items() if len(neighbors) >= params.min_samples
    }
    for i, (role, cid) in assigned.items():
        nearby = edges[i] & cores
        expected = "core" if i in cores else "border" if nearby else "noise"
        assert role == expected
        if nearby:
            assert any(assigned[j][1] == cid for j in nearby)
        if role == "core":
            assert all(assigned[j][1] == cid for j in nearby)

    # Traverse only core-to-core edges. Two disconnected components cannot
    # share a candidate, even if both touch the same non-core point.
    remaining = cores.copy()
    components: set[UUID] = set()
    while remaining:
        seed = remaining.pop()
        cid = assigned[seed][1]
        assert cid is not None and cid not in components
        components.add(cid)
        todo = [seed]
        while todo:
            fresh = edges[todo.pop()] & remaining
            remaining -= fresh
            todo.extend(fresh)
    assert len(components) == run.summary["cluster_count"]
