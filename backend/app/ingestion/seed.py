from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.engines.alerts import evaluate_alerts
from app.engines.fire import classify_detections, cluster_and_build_incidents
from app.engines.spread import compute_incident_spread_and_threats
from app.ingestion.importer import import_dataset_zip


def run_seed(zip_path: str | None = None, init_db: bool = False) -> int:
    cfg = get_settings()
    target = Path(zip_path or cfg.DATASET_ZIP_PATH)

    if init_db:
        Base.metadata.create_all(bind=engine)

    if not target.exists():
        print(
            f"[OEW SEED] Dataset archive not found at '{target}'. "
            "Skipping dataset import (never inventing replacement data). "
            "Place track2_earthwatch.zip there and re-run `python -m app.ingestion.seed`."
        )
        return 0

    with SessionLocal() as db:
        batches = import_dataset_zip(db, zip_path=target, settings=cfg)
        summary = classify_detections(db, settings=cfg)
        incidents = cluster_and_build_incidents(db, settings=cfg)
        for inc in incidents:
            compute_incident_spread_and_threats(db, inc, settings=cfg)
        alerts = evaluate_alerts(db, settings=cfg)

    print("=== OEW Seed Complete ===")
    print(f"Imported batches: {len(batches)}")
    print(
        f"Detections classified: total={summary.total}, stationary={summary.stationary}, "
        f"noise={summary.noise}, candidates={summary.wildfire_candidates}, "
        f"heat_sources={summary.heat_sources_found}"
    )
    print(f"Incidents built: {len(incidents)}")
    print(f"Alerts evaluated: {len(alerts)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed OEW database from mentor dataset zip.")
    parser.add_argument("--zip", dest="zip_path", default=None)
    parser.add_argument("--init-db", action="store_true")
    args = parser.parse_args(argv)
    return run_seed(zip_path=args.zip_path, init_db=args.init_db)


if __name__ == "__main__":
    sys.exit(main())
