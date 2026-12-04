"""Read completed ingestion runs, or consume an independent normalized JSONL stream."""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from itertools import batched
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Detection, Raw, Run
from app.db.session import engine
from app.ml.catalog import load_grid
from app.ml.features import Member
from app.ml.history.records import member

from .model import FrozenModel
from .prototype import load_references
from .store import LiveStore


def poll_catalog(store, source, batch_size):
    d = Detection
    with Session(engine()) as db, db.begin():
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        # A later commit can have a lower serial ID. Follow completed source runs.
        processed = {r[0] for r in store.db.execute("SELECT id FROM completed_runs")}
        runs = [
            r
            for r in db.scalars(
                select(Run.run_id)
                .where(Run.status == "completed", Run.source_name == source)
                .order_by(Run.completed_at, Run.run_id)
            )
            if str(r) not in processed
        ]
        if not runs:
            return
        grid, _ = load_grid(db)
        for run in runs:
            stmt = (
                select(
                    d.id,
                    d.detection_id,
                    func.ST_X(d.geom),
                    func.ST_Y(d.geom),
                    d.acq_time,
                    d.frp_mw,
                    d.confidence_numeric,
                    d.confidence_label,
                    d.daynight,
                    d.satellite,
                )
                .join(Raw, Raw.id == d.raw_id)
                .where(Raw.run_id == run)
                .order_by(d.acq_time, d.detection_id)
            )
            for batch in batched(db.execute(stmt), batch_size):
                store.apply(
                    [Member(r[0], source + "/" + r[1], *r[2:]) for r in batch],
                    grid=grid,
                )
            store.apply([], completed_run=str(run))


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--state", type=Path, default=settings().report_dir / "live" / "state.sqlite"
    )
    p.add_argument("--model", type=Path, help="Locally supplied frozen ONNX classifier")
    p.add_argument(
        "--history-root", type=Path, help="Optional local historical reference snapshot"
    )
    p.add_argument("--batch-size", type=int, default=64)
    s = p.add_subparsers(dest="command", required=True)
    s.add_parser(
        "ingest", help="One normalized observation or JSON array per stdin line"
    )
    close = s.add_parser("advance", help="Advance an explicit event-time watermark")
    close.add_argument("timestamp", type=datetime.fromisoformat)
    poll = s.add_parser(
        "poll", help="Consume completed source imports from the read-only catalog"
    )
    poll.add_argument("--source", required=True)
    poll.add_argument(
        "--interval-seconds",
        type=float,
        default=0,
        help="Repeat while positive; zero runs once",
    )
    poll.add_argument(
        "--wall-clock",
        action="store_true",
        help="Advance on idle polls for an operational current-time feed",
    )
    args = p.parse_args()
    if args.batch_size < 1 or getattr(args, "interval_seconds", 0) < 0:
        p.error("Invalid polling or batch size")
    refs, version = (
        load_references(args.history_root) if args.history_root else ((), None)
    )
    store = LiveStore(
        args.state,
        model=FrozenModel(args.model) if args.model else None,
        references=refs,
        reference_version=version,
    )
    try:
        if args.command == "ingest":
            for line in sys.stdin:
                if not line.strip():
                    continue
                data = json.loads(line)
                for batch in batched(
                    data if isinstance(data, list) else [data], args.batch_size
                ):
                    print(
                        json.dumps(store.apply([member(r) for r in batch])), flush=True
                    )
        elif args.command == "advance":
            print(json.dumps(store.apply([], advance_to=args.timestamp)))
        else:
            while True:
                poll_catalog(store, args.source, args.batch_size)
                if args.wall_clock:
                    store.apply([], advance_to=datetime.now(UTC))
                if not args.interval_seconds:
                    break
                time.sleep(args.interval_seconds)
    finally:
        store.db.close()


if __name__ == "__main__":
    main()
