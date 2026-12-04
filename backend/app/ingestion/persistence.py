"""Bulk insert with database-enforced identity, including concurrent imports."""

from sqlalchemy import select, tuple_, update
from sqlalchemy.dialects.postgresql import insert

from app.db.models import (
    Depot,
    Detection,
    Environment,
    Event,
    IndustrialHeatSource,
    Observation,
    Raw,
    Zone,
)

TABLES = {
    "detection": Detection,
    "event": Event,
    "zone": Zone,
    "depot": Depot,
    "environment": Environment,
    "industrial_heat_source": IndustrialHeatSource,
}

KEYS = {
    "detection": ("detection_id",),
    "environment": ("grid_id", "timestamp"),
    "event": ("event_id",),
    "zone": ("zone_id",),
    "depot": ("depot_id",),
    "industrial_heat_source": ("source_id",),
}


def flag_conflicts(db, kind, rows, audit, accepted):
    """Compare original payloads so conflicting keys remain visible to reviewers."""
    model = TABLES[kind]
    keys = KEYS[kind]
    pending = {
        row["raw_id"]: tuple(row[k] for k in keys)
        for row in rows
        if row["raw_id"] not in accepted
    }
    if not pending:
        return
    columns = [getattr(model, k) for k in keys]
    stmt = (
        select(*columns, Raw.payload)
        .select_from(model)
        .join(Raw, model.raw_id == Raw.id)
        .where(
            model.source == rows[0]["source"],
            tuple_(*columns).in_(list(pending.values())),
        )
    )
    originals = {tuple(row[:-1]): row[-1] for row in db.execute(stmt)}
    changes = []
    for raw_id, key in pending.items():
        item = audit[raw_id]
        if originals[key] != item["payload"]:
            item["issues"].append(
                "same key, different raw payload: review retained first record"
            )
            changes.append(dict(id=raw_id, issues=item["issues"]))
    if changes:
        db.execute(update(Raw), changes)


def insert_new(db, model, rows):
    if not rows:
        return set()
    table = model.__table__
    stmt = insert(table).on_conflict_do_nothing().returning(table.c.raw_id)
    return set(db.scalars(stmt, rows))


def persist(db, raw, groups):
    db.execute(Raw.__table__.insert(), raw)
    accepted = set()
    for kind, rows in groups.items():
        if kind != "event":
            accepted.update(insert_new(db, TABLES[kind], rows))
            continue
        children = [r.pop("observations") for r in rows]
        accepted.update(insert_new(db, Event, rows))
        ids = dict(
            db.execute(
                select(Event.event_id, Event.id).where(
                    Event.source == rows[0]["source"],
                    Event.event_id.in_([r["event_id"] for r in rows]),
                )
            ).all()
        )
        observations = [
            dict(**obs, event_fk=ids[r["event_id"]], raw_id=r["raw_id"])
            for r, items in zip(rows, children)
            for obs in items
        ]
        accepted.update(insert_new(db, Observation, observations))
    duplicates = [
        r["id"] for r in raw if r["outcome"] == "accepted" and r["id"] not in accepted
    ]
    if duplicates:
        audit = {r["id"]: r for r in raw}
        for kind, rows in groups.items():
            flag_conflicts(db, kind, rows, audit, accepted)
        db.execute(
            update(Raw).where(Raw.id.in_(duplicates)).values(outcome="duplicate")
        )
    for r in raw:
        if r["outcome"] == "accepted" and r["id"] not in accepted:
            r["outcome"] = "duplicate"
