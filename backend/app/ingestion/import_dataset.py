from __future__ import annotations

import argparse
import sys

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.ingestion.importer import import_dataset_zip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import OEW mentor dataset zip idempotently.")
    parser.add_argument(
        "--zip",
        dest="zip_path",
        default=None,
        help="Path to track2_earthwatch.zip (defaults to DATASET_ZIP_PATH).",
    )
    parser.add_argument(
        "--init-db",
        action="store_true",
        help="Create tables if they do not exist before importing.",
    )
    args = parser.parse_args(argv)

    if args.init_db:
        Base.metadata.create_all(bind=engine)

    cfg = get_settings()
    with SessionLocal() as db:
        try:
            batches = import_dataset_zip(db, zip_path=args.zip_path, settings=cfg)
        except FileNotFoundError as exc:
            print(f"[OEW IMPORT ERROR] {exc}", file=sys.stderr)
            return 1

    print("=== OEW Dataset Import Report ===")
    for b in batches:
        print(
            f"- {b.file_name} [{b.status}] hash={b.file_hash[:12]} "
            f"total={b.total_rows} valid={b.valid_rows} partial={b.partial_rows} "
            f"duplicates={b.duplicate_rows} rejected={b.rejected_rows} "
            f"reasons={b.rejection_reasons}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
