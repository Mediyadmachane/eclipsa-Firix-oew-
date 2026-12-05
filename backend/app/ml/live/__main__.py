"""CLI to poll completed OEW imports or feed a JSONL detection stream into LiveStore."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from itertools import batched
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.ml.catalog import detection_to_member, load_grid
from app.ml.history.records import member
from app.models import ImportBatch, ThermalDetection

from .model import FrozenModel
from .prototype import load_references
from .store import LiveStore


def poll_catalog(store: LiveStore, source: str | None, batch_size: int) -> None:
    with SessionLocal() as db:
        processed = {r[0] for r in store.db.execute("SELECT id FROM completed_runs")}
        stmt = select(ImportBatch).where(ImportBatch.status == "completed")
        if source:
            stmt = stmt.where(ImportBatch.source_archive == source)
        batches = [
            b
            for b in db.execute(stmt.order_by(ImportBatch.created_at.asc(), ImportBatch.id.asc()))
            .scalars()
            .all()
            if str(b.id) not in processed
        ]
        if not batches:
            return
        grid, _ = load_grid(db)
        for batch_obj in batches:
            dets = (
                db.execute(
                    select(ThermalDetection)
                    .where(ThermalDetection.batch_id == batch_obj.id)
                    .order_by(ThermalDetection.acq_time.asc(), ThermalDetection.detection_id.asc())
                )
                .scalars()
                .all()
            )
            for chunk in batched(dets, batch_size):
                store.apply([detection_to_member(d) for d in chunk], grid=grid)
            store.apply([], completed_run=str(batch_obj.id))


def main() -> None:
    cfg = get_settings()
    p = argparse.ArgumentParser()
    p.add_argument(
        "--state",
        type=Path,
        default=Path(cfg.ML_REPORT_DIR) / "live" / "state.sqlite",
    )
    p.add_argument("--model", type=Path, help="Locally supplied frozen ONNX classifier")
    p.add_argument("--history-root", type=Path, help="Optional local historical reference snapshot")
    p.add_argument("--batch-size", type=int, default=64)
    s = p.add_subparsers(dest="command", required=True)
    s.add_parser("ingest", help="One normalized observation or JSON array per stdin line")
    close = s.add_parser("advance", help="Advance an explicit event-time watermark")
    close.add_argument("timestamp", type=datetime.fromisoformat)
    poll = s.add_parser("poll", help="Consume completed OEW batches from DB catalog")
    poll.add_argument("--source", default=None)
    poll.add_argument("--interval-seconds", type=float, default=0)
    poll.add_argument("--wall-clock", action="store_true")
    args = p.parse_args()
    if args.batch_size < 1 or getattr(args, "interval_seconds", 0) < 0:
        p.error("Invalid polling or batch size")
    refs, version = load_references(args.history_root) if args.history_root else ((), None)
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
                for batch in batched(data if isinstance(data, list) else [data], args.batch_size):
                    print(json.dumps(store.apply([member(r) for r in batch])), flush=True)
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
