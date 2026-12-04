import argparse
import json
from datetime import date, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.clustering.algorithm import Parameters
from app.clustering.schemas import RunOut as ClusterResult
from app.clustering.service import execute
from app.core.config import settings
from app.db.session import engine
from app.ingestion.industrial import WorldBankGasFlares
from app.ingestion.remote import Eonet, Firms
from app.ingestion.service import ingest
from app.ingestion.sources import mentor
from app.ml.audit import prepare, publish
from app.schemas import RunOut


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="source", required=True)
    sub.add_parser("mentor")
    audit = sub.add_parser(
        "ml-audit", help="Export a read-only training-readiness audit"
    )
    audit.add_argument("--run-id", type=UUID, required=True)
    audit.add_argument(
        "--verified-reviews",
        type=Path,
        help="Independently reviewed incident ledger (CSV)",
    )
    audit.add_argument(
        "--holdout-from",
        type=datetime.fromisoformat,
        help="Optional timezone-aware boundary for grouped class-support counts",
    )
    defaults = Parameters()
    c = sub.add_parser(
        "cluster",
        help="Group normalized thermal observations",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    c.add_argument(
        "--source",
        dest="detection_source",
        default="mentor.firms",
        help="Exact detection source",
    )
    c.add_argument(
        "--radius-m",
        type=float,
        default=defaults.radius_m,
        help="Maximum pair distance in metres",
    )
    c.add_argument(
        "--window-minutes",
        type=int,
        default=defaults.window_minutes,
        help="Maximum pair time gap in minutes",
    )
    c.add_argument(
        "--min-samples",
        type=int,
        default=defaults.min_samples,
        help="Core neighborhood size including self",
    )
    e = sub.add_parser("eonet")
    e.add_argument("start", type=date.fromisoformat)
    e.add_argument("end", type=date.fromisoformat)
    f = sub.add_parser("firms")
    f.add_argument("product")
    f.add_argument("area")
    f.add_argument("start", type=date.fromisoformat)
    f.add_argument("--days", type=int, default=1)
    sub.add_parser(
        "industrial-flares", help="Import the World Bank gas-flare reference layer"
    )
    args = parser.parse_args()
    if args.source == "ml-audit":
        try:
            with Session(engine()) as db, db.begin():
                db.execute(
                    text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                )
                bundle = prepare(
                    db, args.run_id, args.verified_reviews, args.holdout_from
                )
            output = publish(bundle, settings().report_dir / "ml")
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        except SQLAlchemyError:
            parser.error(
                "Audit could not read the catalog. Check connectivity and that the selected database contains revision 0002."
            )
        print(json.dumps(dict(output=str(output), **bundle["readiness"]), indent=2))
        return 0
    if args.source == "cluster":
        try:
            params = Parameters(
                radius_m=args.radius_m,
                window_minutes=args.window_minutes,
                min_samples=args.min_samples,
            )
            with Session(engine()) as db, db.begin():
                run, reused = execute(db, args.detection_source, params)
                output = ClusterResult.model_validate(run).model_dump(mode="json")
        except ValueError as exc:
            parser.error(str(exc))
        except SQLAlchemyError:
            parser.error(
                "Clustering database operation failed. Check connectivity and run alembic upgrade head."
            )
        print(json.dumps(dict(**output, reused=reused), indent=2))
        return 0
    cfg = settings()
    if args.source == "mentor":
        sources = mentor(cfg.data_dir)
    elif args.source == "eonet":
        sources = [Eonet(cfg, args.start, args.end)]
    elif args.source == "industrial-flares":
        sources = [WorldBankGasFlares(cfg.industrial_data_dir)]
    else:
        sources = [Firms(cfg, args.product, args.area, args.start, args.days)]
    with Session(engine(), expire_on_commit=False) as db:
        runs = [RunOut.model_validate(ingest(db, s, cfg)) for s in sources]
    print(json.dumps([r.model_dump(mode="json") for r in runs], indent=2))
    return int(any(r.status == "failed" for r in runs))


if __name__ == "__main__":
    raise SystemExit(main())
