import csv
import json
import logging
from collections import Counter, defaultdict
from datetime import UTC, datetime
from itertools import batched
from uuid import uuid4
from zipfile import BadZipFile

from sqlalchemy.exc import SQLAlchemyError

from app.db.models import Run

from .normalize import NORMALIZERS
from .persistence import persist
from .sources import Adapter, SourceError
from .validation import Invalid

log = logging.getLogger(__name__)


def prepare(run, items):
    raw = []
    groups = defaultdict(list)
    for position, record in items:
        issues = []
        row = dict(
            id=uuid4(),
            run_id=run.run_id,
            position=position,
            kind=record.kind,
            payload=record.payload,
            outcome="accepted",
            issues=issues,
        )
        raw.append(row)
        try:
            fields = record.fields if record.fields is not None else record.payload
            if not isinstance(fields, dict):
                raise Invalid("expected object")
            if "__extra__" in fields:
                raise Invalid("extra CSV columns")
            normalized = NORMALIZERS[record.kind](fields, issues)
            groups[record.kind].append(
                dict(**normalized, source=run.source_name, raw_id=row["id"])
            )
        except Invalid as exc:
            issues.append(str(exc))
            row["outcome"] = "rejected"
    return raw, groups


def failure(exc):
    if isinstance(exc, SourceError):
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return "Missing source file or archive"
    if isinstance(exc, (BadZipFile, UnicodeError, csv.Error, json.JSONDecodeError)):
        return "Malformed source document"
    if isinstance(exc, SQLAlchemyError):
        return "Database operation failed"
    return "Import failed (" + type(exc).__name__ + ")"


def ingest(db, adapter: Adapter, config):
    run = Run(
        source_name=adapter.name, source_type=adapter.mode, source_file=adapter.filename
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    run_id = run.run_id
    counts = Counter()
    reasons = Counter()
    details = []
    warnings = 0
    try:
        for items in batched(enumerate(adapter.records(), 1), config.batch_size):
            raw, groups = prepare(run, items)
            persist(db, raw, groups)
            for row in raw:
                outcome = row["outcome"]
                issues = row["issues"]
                counts[outcome] += 1
                warnings += len(issues) - int(outcome == "rejected")
                reasons.update(issues)
                if issues or outcome == "duplicate":
                    details.append(
                        dict(
                            position=row["position"],
                            kind=row["kind"],
                            outcome=outcome,
                            issues=issues,
                        )
                    )
        run.total_records = sum(counts.values())
        run.accepted_records = counts["accepted"]
        run.duplicate_records = counts["duplicate"]
        run.rejected_records = counts["rejected"]
        run.warning_count = warnings
        run.error_count = counts["rejected"]
        run.summary = dict(reasons=dict(reasons), metadata=adapter.metadata)
        run.status = "completed"
        run.completed_at = datetime.now(UTC)
        db.commit()
    except Exception as exc:
        db.rollback()
        run = db.get(Run, run_id)
        run.status = "failed"
        run.completed_at = datetime.now(UTC)
        run.error_count = 1
        run.summary = {
            "failure": failure(exc),
            "rolled_back_records": sum(counts.values()),
        }
        db.commit()
        details = []
        log.error("Import %s failed (%s)", run_id, type(exc).__name__)
    db.refresh(run)
    try:
        config.report_dir.mkdir(parents=True, exist_ok=True)
        report = {c.name: getattr(run, c.name) for c in Run.__table__.columns}
        with (config.report_dir / f"{run_id}.json").open("x", encoding="utf8") as f:
            json.dump(dict(**report, records=details), f, default=str, indent=2)
    except OSError:
        log.warning("Cannot write report for %s. Database audit retained.", run_id)
    return run
