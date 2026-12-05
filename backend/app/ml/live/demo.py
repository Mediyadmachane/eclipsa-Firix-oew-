"""Replay one real exported candidate through the provisional alert path."""

from __future__ import annotations

import argparse
import json
from itertools import batched
from pathlib import Path

from app.core.config import get_settings
from app.ml.history.acquire import ASSETS, snapshot
from app.ml.history.records import firms_members

from .prototype import load_references
from .store import LiveStore, updates


def run(root: Path, dataset: Path, state: Path) -> dict:
    rows = [
        json.loads(line)
        for line in (dataset / "features.jsonl").read_text(encoding="utf8").splitlines()
    ]
    if not rows:
        raise ValueError("The dataset has no candidate clusters")
    row = max(rows, key=lambda r: (r["features"]["detection_count"], r["cluster_id"]))
    asset = ASSETS[row["source_asset"]]
    folder, _ = snapshot(root, asset)
    ids = set(row["member_ids"])
    members = [
        p
        for p in firms_members(folder / asset["file"], row["country"], row["year"])
        if p.detection_id in ids
    ]
    unique = {p.detection_id: p for p in members}
    if set(unique) != ids:
        raise ValueError("Dataset membership differs from the pinned source")
    refs, version = load_references(root)
    store = LiveStore(state, references=refs, reference_version=version)
    try:
        for batch in batched(sorted(unique.values(), key=lambda p: (p.utc, p.detection_id)), 5):
            store.apply(batch)
        last = store.db.execute("SELECT max(seq) FROM alerts").fetchone()[0]
        return updates(state, max(0, last - 1), 1)[0]
    finally:
        store.db.close()


if __name__ == "__main__":
    cfg = get_settings()
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(cfg.ML_REPORT_DIR) / "historical/pilot-v1",
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument(
        "--state",
        type=Path,
        default=Path(cfg.ML_REPORT_DIR) / "live/state.sqlite",
    )
    args = parser.parse_args()
    print(json.dumps(run(args.root, args.dataset, args.state), indent=2))
