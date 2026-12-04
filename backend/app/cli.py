import argparse
import json
from datetime import date

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import engine
from app.ingestion.remote import Eonet, Firms
from app.ingestion.service import ingest
from app.ingestion.sources import mentor
from app.schemas import RunOut


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="source", required=True)
    sub.add_parser("mentor")
    e = sub.add_parser("eonet")
    e.add_argument("start", type=date.fromisoformat)
    e.add_argument("end", type=date.fromisoformat)
    f = sub.add_parser("firms")
    f.add_argument("product")
    f.add_argument("area")
    f.add_argument("start", type=date.fromisoformat)
    f.add_argument("--days", type=int, default=1)
    args = parser.parse_args()
    cfg = settings()
    if args.source == "mentor":
        sources = mentor(cfg.data_dir)
    elif args.source == "eonet":
        sources = [Eonet(cfg, args.start, args.end)]
    else:
        sources = [Firms(cfg, args.product, args.area, args.start, args.days)]
    with Session(engine(), expire_on_commit=False) as db:
        runs = [RunOut.model_validate(ingest(db, s, cfg)) for s in sources]
    print(json.dumps([r.model_dump(mode="json") for r in runs], indent=2))
    return int(any(r.status == "failed" for r in runs))


if __name__ == "__main__":
    raise SystemExit(main())
