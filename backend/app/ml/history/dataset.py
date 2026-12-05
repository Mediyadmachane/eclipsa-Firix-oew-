"""Build one immutable, unlabelled historical dataset unless strict reviewed evidence approves it."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from shapely.geometry import shape

from app.ml.features import SCHEMA_VERSION, EnvironmentFeatures, Member, extract_thermal
from app.ml.spherical import VERSION, Parameters, cluster, identity

from .acquire import ASSETS, MANIFEST, canonical, pending_reason, sha, snapshot
from .records import Reference, firms_members, match, raster_hits, vector_refs

type BinaryClass = Literal["wildfire_associated", "verified_non_fire"]
CLASSES = ("wildfire_associated", "verified_non_fire")


class EvidenceCase(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    country: Literal["US", "DZ"]
    start: date
    end: date
    geometry: dict
    proposed_label: BinaryClass
    source_url: str = Field(min_length=1)
    release: str = Field(min_length=1)
    license: str = Field(min_length=1)
    attribution: str = Field(min_length=1)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    cluster_id: str = Field(min_length=1)
    evidence_source: str = Field(min_length=1)
    evidence_id: str = Field(min_length=1)
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    incident_id: str = Field(min_length=1)
    group_id: str = Field(min_length=1)
    label: BinaryClass
    reviewer: str = Field(min_length=1)
    reviewed_at: AwareDatetime
    rationale: str = Field(min_length=1)
    status: Literal["verified"]


def immutable(parent: Path, name: str, files: dict[str, bytes]) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    dest = parent / name
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp) / name
        stage.mkdir()
        for file, data in files.items():
            (stage / file).write_bytes(data)
        if not dest.exists():
            try:
                stage.rename(dest)
                return dest
            except OSError:
                if not dest.is_dir():
                    raise
        if {p.name for p in dest.iterdir()} != set(files) or any(
            (dest / k).read_bytes() != v for k, v in files.items()
        ):
            raise ValueError("Existing immutable artifact has different contents")
    return dest


def collect_case(root: Path, metadata: Path, original: Path) -> Path:
    case = EvidenceCase.model_validate_json(metadata.read_bytes())
    geom = shape(case.geometry)
    if (
        case.end < case.start
        or geom.is_empty
        or not geom.is_valid
        or geom.geom_type not in ("Polygon", "MultiPolygon", "Point")
    ):
        raise ValueError("Invalid case interval or WGS84 geometry")
    w, s, e, n = geom.bounds
    if not (-180 <= w <= e <= 180 and -90 <= s <= n <= 90):
        raise ValueError("Expected WGS84 geometry")
    body = original.read_bytes()
    if not body:
        raise ValueError("Evidence document is empty")
    key = sha(canonical([case.source, case.source_id]).encode())
    receipt = canonical(dict(original_filename=original.name, sha256=sha(body))).encode()
    return immutable(
        root / "cases",
        key,
        {"case.json": metadata.read_bytes(), "original": body, "receipt.json": receipt},
    )


def reviewed_cases(root: Path):
    refs, provenance = [], {}
    for file in sorted((root / "cases").glob("*/case.json")):
        c = EvidenceCase.model_validate_json(file.read_bytes())
        record = json.loads(file.with_name("receipt.json").read_bytes())
        checksum = sha(file.with_name("original").read_bytes())
        if record["sha256"] != checksum:
            raise ValueError("Case original checksum mismatch")
        source = "case/" + c.source
        refs.append(
            Reference(
                source,
                c.source_id,
                c.start,
                c.end,
                shape(c.geometry),
                c.proposed_label,
                c.country,
            )
        )
        provenance[(source, c.source_id)] = dict(
            original=checksum, metadata=sha(file.read_bytes()), **record
        )
    return refs, provenance


def apply_decisions(rows: list[dict], decisions: list[dict]) -> None:
    index = {r["cluster_id"]: r for r in rows}
    seen, identities, aliases = set(), {}, {}
    for item in decisions:
        d = Decision.model_validate(item)
        row = index.get(d.cluster_id)
        if row is None or d.cluster_id in seen:
            raise ValueError("Unknown or duplicate cluster verdict")
        seen.add(d.cluster_id)
        hits = [
            h
            for h in row["matches"]
            if (h["evidence_source"], h["evidence_id"]) == (d.evidence_source, d.evidence_id)
        ]
        if (
            len(hits) != 1
            or hits[0]["proposed_label"] != d.label
            or hits[0]["evidence_sha256"] != d.evidence_sha256
        ):
            raise ValueError("Verified verdict requires matching, class-specific, pinned evidence")
        if identities.setdefault(d.incident_id, (d.group_id, d.label)) != (
            d.group_id,
            d.label,
        ):
            raise ValueError("Conflicting incident class or group")
        if aliases.setdefault((d.evidence_source, d.evidence_id), d.incident_id) != d.incident_id:
            raise ValueError("One evidence incident cannot become two independent incidents")
        row["annotation"] = {
            **hits[0],
            **d.model_dump(mode="json"),
            "confidence": "verified",
            "review_status": "verified",
        }


def partition(rows: list[dict], cutoff: str) -> list[dict]:
    parents = {}

    def root(key):
        while parents.setdefault(key, key) != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    spans = defaultdict(list)
    for r in rows:
        group = ("cluster", r["cluster_id"])
        a = r["annotation"]
        keys = [("group", a["group_id"])] if a["review_status"] == "verified" else []
        keys.extend(
            (h["evidence_source"], h["evidence_id"])
            for h in r["matches"]
            if h["evidence_source"] != "mcd64"
        )
        for key in keys:
            parents[root(key)] = root(group)
    for r in rows:
        key = root(("cluster", r["cluster_id"]))
        spans[key].extend([r["first_at"][:10], r["observation_time"][:10]])
        for h in r["matches"]:
            spans[key].extend([h["first"], h["last"]])
    split = []
    for r in rows:
        a = r["annotation"]
        if a["review_status"] != "verified":
            continue
        key = root(("cluster", r["cluster_id"]))
        dates = spans[key]
        side = (
            "development"
            if max(dates) < cutoff
            else "later_test"
            if min(dates) >= cutoff
            else "withheld_crossing"
        )
        split.append(
            dict(
                cluster_id=r["cluster_id"],
                incident_id=a["incident_id"],
                group_id=a["group_id"],
                component=key,
                partition=side,
                label=a["label"],
            )
        )
    return split


def coverage(rows: list[dict], split: list[dict]) -> dict:
    cells = defaultdict(list)
    for r in rows:
        a = r["annotation"]
        if a["review_status"] == "verified":
            sources = [a["evidence_source"]]
        else:
            sources = sorted({h["evidence_source"] for h in r["matches"]}) or ["none"]
        for source in sources:
            cells[
                (
                    a["label"] or "unlabelled",
                    r["country"],
                    r["year"],
                    source,
                    a["confidence"],
                )
            ].append(r)
    counts = []
    for (label, country, year, source, confidence), group in sorted(cells.items()):
        counts.append(
            dict(
                label=label,
                country=country,
                year=year,
                source=source,
                confidence=confidence,
                cluster_rows=len(group),
                verified_incidents=len(
                    {r["annotation"]["incident_id"] for r in group if confidence == "verified"}
                ),
            )
        )

    def support(items):
        return {
            label: len({r["incident_id"] for r in items if r["label"] == label})
            for label in CLASSES
        }

    sides = {
        s: support([r for r in split if r["partition"] == s])
        for s in ("development", "later_test", "withheld_crossing")
    }
    enough = all(n for side in ("development", "later_test") for n in sides[side].values())
    return dict(
        clusters=len(rows),
        verified_clusters=len(split),
        independent_verified_incidents=support(split),
        by_class_country_year_source_confidence=counts,
        partition_support=sides,
        evaluation="requires_sample_size_and_diversity_review"
        if enough and len({tuple(r["component"]) for r in split}) > 14
        else "blocked",
        clusters_with_evidence=sum(bool(r["matches"]) for r in rows),
    )


def build(root: Path, decisions_file: Path | None = None) -> Path:
    found, receipts = {}, {}
    for key, asset in ASSETS.items():
        if (root / "raw" / key).exists():
            folder, receipt = snapshot(root, asset)
            found[key] = folder / asset["file"]
            receipts[key] = receipt
    decisions = json.loads(decisions_file.read_bytes()) if decisions_file is not None else []
    case_refs, case_meta = reviewed_cases(root)
    params = Parameters()
    rows, slices = [], []
    for key, asset in ASSETS.items():
        if asset["source"] != "firms" or key not in found:
            continue
        country, year = asset["country"], asset["year"]
        by_id = {}
        raw_total = 0
        for p in firms_members(found[key], country, year):
            raw_total += 1
            prior = by_id.get(p.detection_id)
            if prior is not None and prior != p:
                raise ValueError("Conflicting duplicate detection")
            by_id[p.detection_id] = p
        deduped = sorted(by_id.values(), key=lambda p: (p.utc, p.detection_id))
        samples = [
            Member(
                i,
                p.detection_id,
                p.lon,
                p.lat,
                p.utc,
                p.frp,
                p.confidence_numeric,
                p.confidence_label,
                p.daynight,
                p.satellite,
            )
            for i, p in enumerate(deduped)
        ]
        groups = defaultdict(list)
        for sample, assignment in zip(samples, cluster(samples, params).values(), strict=True):
            if assignment.group is not None:
                groups[assignment.group].append(sample)
        slices.append(
            dict(
                asset=key,
                country=country,
                year=year,
                raw_detections=raw_total,
                duplicates=raw_total - len(samples),
                clusters=len(groups),
            )
        )
        refs = [r for r in case_refs if r.country == country and r.start.year == year]
        digests = {
            k: case_meta[k]["original"]
            for k in case_meta
            if (k[0], k[1]) in {(r.source, r.id) for r in refs}
        }
        ref_assets = [
            a
            for a in ASSETS.values()
            if a["id"] in found and a["year"] == year and a["country"] in (country, "both")
        ]
        for a in ref_assets:
            if a["source"] not in ("fpa", "atlas", "effis"):
                continue
            records = vector_refs(
                dict(a, region=country), found[a["id"]], receipts[a["id"]]["delivery"]
            )
            for ref in records:
                ident = (ref.source, ref.id)
                if ident in digests:
                    raise ValueError("Duplicate reference identity in source extract")
                refs.append(ref)
                digests[ident] = receipts[a["id"]]["sha256"][a["file"]]
        for members in groups.values():
            cid = str(identity("nasa.firms.modis.standard", members))
            hits = match(members, refs)
            for h in hits:
                h["evidence_sha256"] = digests[(h["evidence_source"], h["evidence_id"])]
            for a in ref_assets:
                if a["source"] == "mcd64":
                    for h in raster_hits(a, found[a["id"]], members):
                        hits.append(
                            dict(
                                h,
                                evidence_sha256=receipts[a["id"]]["sha256"][a["file"]],
                            )
                        )
            times = [p.utc for p in members]
            rows.append(
                dict(
                    cluster_id=cid,
                    feature_schema_version=SCHEMA_VERSION,
                    country=country,
                    year=year,
                    first_at=min(times).isoformat(),
                    observation_time=max(times).isoformat(),
                    source_asset=key,
                    member_ids=sorted(p.detection_id for p in members),
                    features=extract_thermal(members).model_dump()
                    | EnvironmentFeatures().model_dump(),
                    matches=hits,
                    annotation=dict(
                        label=None,
                        incident_id=None,
                        confidence="weak" if hits else "unknown",
                        review_status="pending" if hits else "unmatched",
                    ),
                )
            )
    rows.sort(key=lambda r: r["cluster_id"])
    apply_decisions(rows, decisions)
    split = partition(rows, MANIFEST["holdout_from"][:10])
    report = coverage(rows, split)
    source_counts = {}
    for source in MANIFEST["sources"]:
        verified = [
            r["annotation"]
            for r in rows
            if r["annotation"]["review_status"] == "verified"
            and r["annotation"]["evidence_source"] == source
        ]
        source_counts[source] = {
            label: len({a["incident_id"] for a in verified if a["label"] == label})
            for label in CLASSES
        }
    report.update(
        slices=slices,
        pending_assets={
            key: pending_reason(ASSETS[key]) for key in sorted(set(ASSETS) - set(found))
        },
        verified_incidents_by_source_and_class=source_counts,
        source_reference_counts={
            key: len(json.loads(path.read_bytes())["features"])
            for key, path in found.items()
            if ASSETS[key]["source"] == "fpa"
        },
        training_performed=False,
        readiness_reasons=[
            "Verified examples of both binary classes and independent later-period groups are required.",
            "The pilot's verified sample support is insufficient for a meaningful evaluation.",
        ]
        if report["evaluation"] == "blocked"
        else ["Sample size, independence and diversity require review before training."],
    )
    provenance = dict(
        manifest=MANIFEST,
        receipts=receipts,
        cases=[dict(source=k[0], id=k[1], **v) for k, v in sorted(case_meta.items())],
        parameters=params.model_dump(),
        algorithm=VERSION,
        feature_schema=SCHEMA_VERSION,
        export_schema="historical-binary-v1",
    )

    def lines(items):
        return "".join(canonical(r) + "\n" for r in items).encode()

    files = {
        "features.jsonl": lines({k: v for k, v in r.items() if k != "matches"} for r in rows),
        "weak-evidence.jsonl": lines(
            dict(cluster_id=r["cluster_id"], **h) for r in rows for h in r["matches"]
        ),
        "verified.jsonl": lines(
            dict(cluster_id=r["cluster_id"], annotation=r["annotation"])
            for r in rows
            if r["annotation"]["review_status"] == "verified"
        ),
        "grouped-split.jsonl": lines(split),
        "coverage.json": (json.dumps(report, indent=2) + "\n").encode(),
        "provenance.json": canonical(provenance).encode(),
    }
    version = "history-v1-" + sha(canonical({k: sha(v) for k, v in files.items()}).encode())[:16]
    return immutable(root / "exports", version, files)
