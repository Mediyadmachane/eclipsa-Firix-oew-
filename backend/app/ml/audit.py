"""Build a read-only ML dataset audit snapshot & optional immutable directory export."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.ml.spherical import extent
from app.models import EonetEvent, Geofence, ImportBatch, Incident

from .catalog import (
    EVENT_HOURS,
    EVENT_KM,
    WIND_HOURS,
    WIND_KM,
    ensure_utc,
    event_matches_for_incident,
    geofences_for_members,
    load_grid,
    match_grid,
    members_by_incident,
)
from .features import (
    SCHEMA_VERSION,
    EnvironmentFeatures,
    Geography,
    extract_thermal,
    observed_span_km,
)
from .labels import class_support, holdout_inventory, load_reviews

QUALITY_COLUMNS = (
    "cluster_id detection_count first_at last_at duration_hours west south east north "
    "bbox_width_km bbox_height_km extent_diagonal_km observed_span_lower_bound_km "
    "density_per_bbox_km2 mean_frp_mw max_frp_mw unique_observation_times satellite_count "
    "spatial_chain_review temporal_chain_review"
).split()


def encode(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def source_inventory(db: Session) -> dict:
    batches = (
        db.execute(select(ImportBatch).where(ImportBatch.status == "completed")).scalars().all()
    )
    imports = [
        {
            "source_archive": b.source_archive,
            "file_name": b.file_name,
            "file_hash": b.file_hash,
            "valid_rows": b.valid_rows,
        }
        for b in batches
    ]
    events_by_category: dict[str, int] = defaultdict(int)
    geometry_counts: dict[str, int] = defaultdict(int)
    for cat, geom_type, cnt in db.execute(
        select(EonetEvent.category, EonetEvent.geometry_type, func.count()).group_by(
            EonetEvent.category, EonetEvent.geometry_type
        )
    ):
        events_by_category[cat] += cnt
        geometry_counts[geom_type] += cnt
    return dict(
        imports=imports,
        events_by_category=dict(events_by_category),
        event_geometry_counts=dict(geometry_counts),
        zone_count=db.scalar(select(func.count()).select_from(Geofence)) or 0,
    )


def quality_row(inc: Incident, members, thermal, parameters: dict) -> dict:
    span = observed_span_km(members)
    spatial_chain = span * 1000 > 3 * parameters["radius_m"]
    temporal_chain = thermal.duration_hours * 60 > 3 * parameters["window_minutes"]
    return dict(
        cluster_id=inc.incident_code,
        detection_count=len(members),
        first_at=ensure_utc(inc.first_seen).isoformat(),
        last_at=ensure_utc(inc.last_seen).isoformat(),
        duration_hours=thermal.duration_hours,
        **dict(zip(("west", "south", "east", "north"), extent(members), strict=True)),
        bbox_width_km=thermal.bbox_width_km,
        bbox_height_km=thermal.bbox_height_km,
        extent_diagonal_km=thermal.extent_diagonal_km,
        observed_span_lower_bound_km=span,
        density_per_bbox_km2=thermal.detections_per_bbox_km2,
        mean_frp_mw=thermal.mean_frp_mw,
        max_frp_mw=thermal.max_frp_mw,
        unique_observation_times=thermal.unique_observation_times,
        satellite_count=thermal.satellite_count,
        spatial_chain_review=spatial_chain,
        temporal_chain_review=temporal_chain,
    )


def audit_incident(db: Session, inc: Incident, members, parameters: dict, grid, review=None):
    thermal = extract_thermal(members)
    last_seen = ensure_utc(inc.last_seen)
    env, grid_ref = match_grid(grid, thermal.centroid_lon, thermal.centroid_lat, last_seen)
    geography = geofences_for_members(
        db, members, thermal.centroid_lon, thermal.centroid_lat
    ).model_dump()
    possible = event_matches_for_incident(db, inc, members)
    weak_sources = sorted({m["label_source"] for m in possible if m["proposed_label"]})
    annotation = dict(
        label=None,
        quality="weak_candidate" if weak_sources else "unlabelled",
        candidate_sources=weak_sources,
        incident_id=inc.incident_code,
    )
    if review:
        annotation.update(review.model_dump(mode="json", exclude={"run_id", "cluster_id"}))
    features = {**thermal.model_dump(), **env.model_dump()}
    absent = sorted(k for k, value in (features | geography).items() if value is None)
    row = dict(
        cluster_id=inc.incident_code,
        feature_schema_version=SCHEMA_VERSION,
        first_at=ensure_utc(inc.first_seen).isoformat(),
        observation_time=last_seen.isoformat(),
        features=features,
        geography=geography,
        missing_fields=absent,
        grid_reference=grid_ref,
        annotation=annotation,
    )
    return row, quality_row(inc, members, thermal, parameters), possible


def prepare(
    db: Session,
    *,
    incident_ids: list[int] | None = None,
    review_csv: Path | None = None,
    holdout_from=None,
) -> dict:
    """Assemble a read-only ML dataset readiness & feature quality report from DB incidents."""
    cfg = get_settings()
    parameters = {
        "radius_m": cfg.DBSCAN_EPS_KM * 1000.0,
        "window_minutes": cfg.ROLLING_WINDOW_HOURS * 60,
        "min_samples": cfg.DBSCAN_MIN_SAMPLES,
    }
    stmt = select(Incident).order_by(Incident.detection_count.desc(), Incident.id.asc())
    if incident_ids is not None:
        stmt = stmt.where(Incident.id.in_(incident_ids))
    incidents = db.execute(stmt).scalars().all()
    groups = members_by_incident(db, [inc.id for inc in incidents] if incidents else [])
    reviews = load_reviews(review_csv, None, set()) if review_csv else {}
    grid, conflicts = load_grid(db)
    inventory = source_inventory(db)
    inventory.update(usable_grid_keys=len(grid), conflicting_grid_keys=conflicts)

    rows, quality, matches, intervals = [], [], [], {}
    missing: Counter = Counter()
    for inc in incidents:
        members = groups.get(inc.id, [])
        if not members:
            continue
        cid = inc.incident_code
        intervals[cid] = (ensure_utc(inc.first_seen), ensure_utc(inc.last_seen))
        row, q_row, possible = audit_incident(db, inc, members, parameters, grid, reviews.get(cid))
        rows.append(row)
        quality.append(q_row)
        matches.extend(possible)
        missing.update(row["missing_fields"])

    support = class_support(reviews.values())
    reasons = []
    independent_groups = len({r.group_id for r in reviews.values()})
    if independent_groups <= 14:
        reasons.append("At most 14 independently reviewed incident groups are available.")
    if not reviews:
        reasons.append("No independently verified cluster-to-incident labels supplied.")
    if any(s["independent_groups"] < 2 for s in support.values()):
        reasons.append("At least one target class cannot occupy two independent partitions.")
    holdout = holdout_inventory(reviews, intervals, holdout_from) if holdout_from else None
    if holdout and any(
        s["independent_incidents"] == 0
        for side in ("before", "later")
        for s in holdout[side].values()
    ):
        reasons.append(
            "The proposed chronological holdout lacks a target class on at least one side."
        )

    schema = dict(
        version=SCHEMA_VERSION,
        thermal=ThermalSchemaInfo.thermal_json_schema(),
        environment=EnvironmentFeatures.model_json_schema(),
        geography=Geography.model_json_schema(),
        predictor_fields=sorted(
            ThermalSchemaInfo.predictor_fields() | EnvironmentFeatures.model_fields.keys()
        ),
    )
    evidence_clusters = {m["cluster_id"] for m in matches}
    wildfire_candidates = {m["cluster_id"] for m in matches if m["proposed_label"] == "wildfire"}
    report = dict(
        decision="blocked" if reasons else "requires_manual_sample_size_and_diversity_review",
        reasons=reasons,
        candidate_clusters=len(rows),
        verified_clusters=len(reviews),
        independent_verified_incidents=len({r.incident_id for r in reviews.values()}),
        independent_verified_groups=independent_groups,
        by_class=support,
        eonet_geometry_matches=len(matches),
        clusters_with_any_eonet_match=len(evidence_clusters),
        unmatched_clusters=len(rows) - len(evidence_clusters),
        clusters_with_weak_wildfire_candidate=len(wildfire_candidates),
        clusters_over_24h=sum(q["duration_hours"] > 24 for q in quality),
        spatial_chain_flags=sum(q["spatial_chain_review"] for q in quality),
        temporal_chain_flags=sum(q["temporal_chain_review"] for q in quality),
        feature_non_null_counts={
            k: len(rows) - missing[k]
            for k in schema["predictor_fields"] + list(Geography.model_fields)
        },
        first_observation=min((r["first_at"] for r in rows), default=None),
        last_observation=max((r["observation_time"] for r in rows), default=None),
        holdout_support=holdout,
        required_data=[
            "Independently adjudicated, dated and geolocated incidents for every target class with source references and reviewers.",
            "Resolve long chains and recurring sites, record incident IDs and a common split group for related episodes.",
            "Collect separate regions, seasons, sites and sensor regimes, including documented non-fire causes.",
            "Size a later held-out incident cohort for the required per-class uncertainty and reserve separate development incidents.",
        ],
    )
    return dict(
        schema=schema,
        rows=rows,
        quality=quality,
        matches=matches,
        readiness=report,
        provenance=dict(
            algorithm="rolling-spatiotemporal-dbscan",
            parameters=parameters,
            catalog=inventory,
            bounds=dict(
                wind_km=WIND_KM,
                wind_hours=WIND_HOURS,
                event_km=EVENT_KM,
                event_hours=EVENT_HOURS,
            ),
        ),
    )


class ThermalSchemaInfo:
    @staticmethod
    def thermal_json_schema() -> dict:
        from .features import Thermal

        return Thermal.model_json_schema()

    @staticmethod
    def predictor_fields():
        from .features import Thermal

        return Thermal.model_fields.keys()


def publish(bundle: dict, root: Path) -> Path:
    digest = hashlib.sha256(encode(bundle).encode()).hexdigest()
    version = f"{SCHEMA_VERSION}-{digest[:16]}"

    def json_file(value) -> str:
        return (
            json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"
        )

    def lines(items) -> str:
        return "".join(encode(item) + "\n" for item in items)

    csv_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(csv_buffer, fieldnames=QUALITY_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(bundle["quality"])
    files = {
        "features.jsonl": lines(dict(**row, dataset_version=version) for row in bundle["rows"]),
        "cluster-quality.csv": csv_buffer.getvalue(),
        "eonet-matches.jsonl": lines(bundle["matches"]),
        "schema.json": json_file(bundle["schema"]),
        "readiness.json": json_file(bundle["readiness"]),
        "manifest.json": json_file(
            dict(dataset_version=version, content_sha256=digest, **bundle["provenance"])
        ),
    }
    root.mkdir(parents=True, exist_ok=True)
    target = root / version
    with TemporaryDirectory(dir=root, prefix=".audit-") as temp:
        stage = Path(temp) / version
        stage.mkdir()
        for name, content in files.items():
            (stage / name).write_bytes(content.encode())
        if not target.exists():
            try:
                stage.rename(target)
                return target
            except OSError:
                if not target.is_dir():
                    raise
        for name, content in files.items():
            path = target / name
            if not path.is_file() or path.read_bytes() != content.encode():
                raise ValueError(f"Existing dataset differs at {path}")
    return target
