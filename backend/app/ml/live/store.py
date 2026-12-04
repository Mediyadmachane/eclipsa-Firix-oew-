"""Incremental connected components over recent members. One SQLite writer transaction per batch."""

import json
import sqlite3
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

from app.clustering.algorithm import Parameters, extent
from app.ml.catalog import match_grid
from app.ml.features import SCHEMA_VERSION, Member, distance_km, extract_thermal
from app.ml.history.acquire import canonical

from .prototype import VERSION as PROTOTYPE_VERSION
from .prototype import describe, reference_matches

DEFAULT_LATENESS_SECONDS = 900


def packed(p):
    row = asdict(p)
    row.pop("key")
    row["time"] = p.utc.isoformat()
    return canonical(row)


def unpack(payload):
    data = json.loads(payload)
    data["time"] = datetime.fromisoformat(data["time"])
    return Member(key=0, **data)


class LiveStore:
    def __init__(
        self,
        path: Path,
        params=None,
        lateness=DEFAULT_LATENESS_SECONDS,
        model=None,
        references=(),
        reference_version=None,
    ):
        self.params = params or Parameters()
        if lateness < 0:
            raise ValueError("Lateness must be nonnegative")
        self.lateness = lateness
        self.model = model
        self.references = references
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS clusters (id TEXT PRIMARY KEY, first REAL,last REAL,
                n INTEGER, closed INTEGER DEFAULT 0, emitted INTEGER DEFAULT 0);
            CREATE INDEX IF NOT EXISTS active_time ON clusters(closed,last);
            CREATE TABLE IF NOT EXISTS members (id TEXT PRIMARY KEY,t REAL,lat REAL,lon REAL,
                cid TEXT,payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS member_time ON members(t,lat);
            CREATE INDEX IF NOT EXISTS membership ON members(cid);
            CREATE TABLE IF NOT EXISTS alerts(seq INTEGER PRIMARY KEY AUTOINCREMENT,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS latest_features(cid TEXT PRIMARY KEY,features TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS latest_references(cid TEXT PRIMARY KEY,matches TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS completed_runs(id TEXT PRIMARY KEY);
        """)
        policy = canonical(
            dict(
                algorithm="live-connected-v1",
                schema=SCHEMA_VERSION,
                parameters=self.params.model_dump(),
                lateness=lateness,
                model=model.version if model else None,
                prototype=PROTOTYPE_VERSION,
                references=reference_version,
            )
        )
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO config VALUES ('policy',?)", (policy,)
            )
        if (
            policy
            != self.db.execute(
                "SELECT value FROM config WHERE key='policy'"
            ).fetchone()[0]
        ):
            self.db.close()
            raise ValueError("Use a new live state file for a changed policy or model")

    def emit(self, event):
        self.db.execute("INSERT INTO alerts(payload) VALUES (?)", (canonical(event),))

    def attach(self, p, ts, affected):
        radius = self.params.radius_m / 1000
        window = self.params.window_minutes * 60
        lat_range = radius / 111.19
        nearby = self.db.execute(
            """SELECT cid,lat,lon FROM members WHERE t BETWEEN ? AND ?
            AND lat BETWEEN ? AND ? AND cid IS NOT NULL""",
            (ts - window, ts + window, p.lat - lat_range, p.lat + lat_range),
        )
        ids = {
            r["cid"]
            for r in nearby
            if distance_km(p.lon, p.lat, r["lon"], r["lat"]) <= radius
        }
        if not ids:
            cid = str(uuid5(NAMESPACE_URL, "OEW/live-connected-v1/" + p.detection_id))
            self.db.execute(
                "INSERT INTO clusters(id,first,last,n) VALUES (?,?,?,1)", (cid, ts, ts)
            )
        else:
            # Choose earliest seeded component, then ID. Closed components cannot fall inside the watermark.
            clusters = sorted(
                (
                    self.db.execute(
                        "SELECT * FROM clusters WHERE id=?", (i,)
                    ).fetchone()
                    for i in ids
                ),
                key=lambda r: (r["first"], r["id"]),
            )
            cid = clusters[0]["id"]
            for old in clusters[1:]:
                self.db.execute(
                    "UPDATE members SET cid=? WHERE cid=?", (cid, old["id"])
                )
                self.db.execute("DELETE FROM clusters WHERE id=?", (old["id"],))
                self.db.execute("DELETE FROM latest_features WHERE cid=?", (old["id"],))
                self.db.execute(
                    "DELETE FROM latest_references WHERE cid=?", (old["id"],)
                )
                affected.discard(old["id"])
                if old["emitted"]:
                    self.emit(
                        dict(cluster_id=old["id"], stage="merged", superseded_by=cid)
                    )
            self.db.execute(
                "UPDATE clusters SET first=?,last=?,n=? WHERE id=?",
                (
                    min(ts, clusters[0]["first"]),
                    max(ts, max(r["last"] for r in clusters)),
                    1 + sum(r["n"] for r in clusters),
                    cid,
                ),
            )
        affected.add(cid)
        return cid

    def apply(self, points, *, advance_to=None, grid=(), completed_run=None):
        started = perf_counter()
        feature_times, inference_times, prototype_times = [], [], []
        duplicates = late = 0
        affected = set()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            value = self.db.execute(
                "SELECT value FROM config WHERE key='max_time'"
            ).fetchone()
            latest = float(value[0]) if value else float("-inf")
            for p in sorted(points, key=lambda m: (m.utc, m.detection_id)):
                if p.problem() or not p.detection_id:
                    raise ValueError("Invalid incoming observation")
                payload = packed(p)
                prior = self.db.execute(
                    "SELECT payload FROM members WHERE id=?", (p.detection_id,)
                ).fetchone()
                if prior:
                    if prior[0] != payload:
                        raise ValueError("Conflicting replay of detection ID")
                    duplicates += 1
                    continue
                ts = p.utc.timestamp()
                if ts < latest - self.lateness:
                    cid = None
                    late += 1
                else:
                    cid = self.attach(p, ts, affected)
                    latest = max(latest, ts)
                self.db.execute(
                    "INSERT INTO members VALUES (?,?,?,?,?,?)",
                    (p.detection_id, ts, p.lat, p.lon, cid, payload),
                )
            if advance_to is not None:
                if advance_to.utcoffset() is None:
                    raise ValueError("Watermark requires a timezone")
                latest = max(latest, advance_to.timestamp())
            if latest != float("-inf"):
                self.db.execute(
                    "INSERT OR REPLACE INTO config VALUES ('max_time',?)",
                    (str(latest),),
                )
            close_before = latest - self.lateness - self.params.window_minutes * 60
            closing = {
                r[0]
                for r in self.db.execute(
                    "SELECT id FROM clusters WHERE closed=0 AND last<?", (close_before,)
                )
            }
            self.db.execute(
                "UPDATE clusters SET closed=1 WHERE closed=0 AND last<?",
                (close_before,),
            )
            for cid in sorted(affected | closing):
                c = self.db.execute(
                    "SELECT * FROM clusters WHERE id=?", (cid,)
                ).fetchone()
                is_watch = c["n"] < self.params.min_samples
                stage = (
                    "watch" if is_watch else "closed" if c["closed"] else "provisional"
                )
                cutoff = datetime.fromtimestamp(c["last"], UTC)
                members = [
                    unpack(r[0])
                    for r in self.db.execute(
                        "SELECT payload FROM members WHERE cid=?", (cid,)
                    )
                ]
                if cid in affected:
                    begin = perf_counter()
                    thermal = extract_thermal(members)
                    env, _ = match_grid(
                        grid, thermal.centroid_lon, thermal.centroid_lat, cutoff
                    )
                    features = thermal.model_dump() | env.model_dump()
                    feature_times.append((perf_counter() - begin) * 1000)
                    self.db.execute(
                        "INSERT OR REPLACE INTO latest_features VALUES (?,?)",
                        (cid, canonical(features)),
                    )
                    begin = perf_counter()
                    matches = reference_matches(members, self.references)
                    self.db.execute(
                        "INSERT OR REPLACE INTO latest_references VALUES (?,?)",
                        (cid, canonical(matches)),
                    )
                else:
                    features = json.loads(
                        self.db.execute(
                            "SELECT features FROM latest_features WHERE cid=?", (cid,)
                        ).fetchone()[0]
                    )
                    begin = perf_counter()
                    matches = json.loads(
                        self.db.execute(
                            "SELECT matches FROM latest_references WHERE cid=?", (cid,)
                        ).fetchone()[0]
                    )
                prototype = describe(features, stage, matches)
                prototype_times.append((perf_counter() - begin) * 1000)
                probs = None
                if self.model and not is_watch and stage in self.model.stages:
                    begin = perf_counter()
                    probs = self.model.predict(features)
                    inference_times.append((perf_counter() - begin) * 1000)
                self.emit(
                    dict(
                        incident_id=f"live:{cid}",
                        status="watch" if is_watch else "candidate",
                        candidate_status="watch" if is_watch else "candidate",
                        cluster_id=cid,
                        stage=stage,
                        first_at=datetime.fromtimestamp(c["first"], UTC).isoformat(),
                        last_at=cutoff.isoformat(),
                        bbox=list(extent(members)),
                        observation_time=cutoff.isoformat(),
                        feature_schema_version=SCHEMA_VERSION,
                        features=features,
                        probabilities=probs,
                        model_version=self.model.version if probs is not None else None,
                        prototype=prototype,
                        observed_impact=dict(
                            extent_diagonal_km=features["extent_diagonal_km"],
                            maximum_frp_mw=features["max_frp_mw"],
                        ),
                    )
                )
                self.db.execute("UPDATE clusters SET emitted=1 WHERE id=?", (cid,))
            if completed_run:
                self.db.execute(
                    "INSERT OR IGNORE INTO completed_runs VALUES (?)", (completed_run,)
                )
        return dict(
            feature_ms=feature_times,
            inference_ms=inference_times,
            prototype_ms=prototype_times,
            end_to_end_ms=(perf_counter() - started) * 1000,
            duplicates=duplicates,
            late=late,
        )


def updates(path, after, limit):
    if not path.exists():
        return []
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        return [
            dict(seq=seq, **json.loads(payload))
            for seq, payload in db.execute(
                "SELECT seq,payload FROM alerts WHERE seq>? ORDER BY seq LIMIT ?",
                (after, limit),
            )
        ]
    finally:
        db.close()
