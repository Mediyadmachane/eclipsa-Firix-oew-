"""High-level ML feature extraction, prediction & live alert orchestration services."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ml.catalog import (
    ensure_utc,
    event_matches_for_incident,
    geofences_for_members,
    load_grid,
    match_grid,
    members_for_incident,
)
from app.ml.features import (
    SCHEMA_VERSION,
    Member,
    extract_thermal,
)
from app.ml.lifecycle import MLModelRegistry, ml_registry
from app.ml.live.prototype import describe, reference_matches
from app.ml.live.store import updates
from app.models import Incident, MLPrediction


def _fallback_member_from_incident(inc: Incident) -> Member:
    return Member(
        key=inc.id,
        detection_id=f"incident:{inc.incident_code}:centroid",
        lon=inc.centroid_lon,
        lat=inc.centroid_lat,
        time=ensure_utc(inc.last_seen),
        frp=inc.max_frp_mw if inc.max_frp_mw > 0 else None,
    )


def extract_incident_features(db: Session, inc: Incident) -> dict:
    """Extract canonical `cluster-close-v1` features + geographic context for an OEW Incident."""
    members = members_for_incident(db, inc.id)
    if not members:
        members = [_fallback_member_from_incident(inc)]
    thermal = extract_thermal(members)
    grid, _ = load_grid(db)
    last_seen = ensure_utc(inc.last_seen)
    env, grid_ref = match_grid(grid, thermal.centroid_lon, thermal.centroid_lat, last_seen)
    geo = geofences_for_members(db, members, thermal.centroid_lon, thermal.centroid_lat)
    eonet_matches = event_matches_for_incident(db, inc, members)
    features = thermal.model_dump() | env.model_dump()
    geo_dict = geo.model_dump()
    missing_fields = sorted(k for k, v in (features | geo_dict).items() if v is None)
    return {
        "incident": inc,
        "members": members,
        "thermal": thermal,
        "environment": env,
        "geography": geo,
        "features": features,
        "missing_fields": missing_fields,
        "grid_reference": grid_ref,
        "eonet_matches": eonet_matches,
    }


def _run_model_inference(
    features: dict,
    *,
    stage: str,
    registry: MLModelRegistry,
) -> tuple[str, str | None, dict[str, float] | None, str | None]:
    model = registry.get_model()
    if model is None or stage not in model.stages:
        return "not_trained", None, None, None
    probs = model.predict(features)
    predicted_label = max(probs.items(), key=lambda item: item[1])[0] if probs else None
    return "model_output", predicted_label, probs, model.version


def predict_for_members(
    db: Session,
    members: list[Member],
    *,
    stage: str = "closed",
    cluster_key: str = "ad-hoc",
    incident_id: int | None = None,
    persist: bool = False,
    registry: MLModelRegistry = ml_registry,
    eonet_refs: list | None = None,
) -> dict:
    """Compute features, prototype observation support, and cached ONNX prediction."""
    started = perf_counter()
    thermal = extract_thermal(members)
    grid, _ = load_grid(db)
    cutoff = max(p.utc for p in members)
    env, grid_ref = match_grid(grid, thermal.centroid_lon, thermal.centroid_lat, cutoff)
    geo = geofences_for_members(db, members, thermal.centroid_lon, thermal.centroid_lat)
    features = thermal.model_dump() | env.model_dump()
    missing_fields = sorted(k for k, v in (features | geo.model_dump()).items() if v is None)

    hist_refs = reference_matches(members, registry.references) if registry.references else []
    refs_out = list(eonet_refs or []) + hist_refs
    prototype = describe(features, stage, refs_out)
    inf_status, pred_label, probs, model_version = _run_model_inference(
        features, stage=stage, registry=registry
    )
    latency_ms = round((perf_counter() - started) * 1000.0, 3)

    prediction_id: int | None = None
    if persist:
        record = MLPrediction(
            incident_id=incident_id,
            cluster_key=cluster_key,
            schema_version=SCHEMA_VERSION,
            model_version=model_version,
            inference_status=inf_status,
            predicted_label=pred_label,
            probabilities=probs,
            prototype_score=float(prototype["score"]),
            prototype_components=prototype["score_components"],
            feature_vector=features,
            missing_fields=missing_fields,
            latency_ms=latency_ms,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        prediction_id = record.id

    return {
        "prediction_id": prediction_id,
        "incident_id": incident_id,
        "cluster_key": cluster_key,
        "schema_version": SCHEMA_VERSION,
        "stage": stage,
        "thermal": thermal,
        "environment": env,
        "geography": geo,
        "features": features,
        "missing_fields": missing_fields,
        "grid_reference": grid_ref,
        "classification": {
            "status": inf_status,
            "label": pred_label,
            "probabilities": probs,
            "model_version": model_version,
        },
        "prototype": prototype,
        "latency_ms": latency_ms,
    }


def predict_for_incident(
    db: Session,
    inc: Incident,
    *,
    persist: bool = True,
    registry: MLModelRegistry = ml_registry,
) -> dict:
    """Evaluate ML features, observation support & cached ONNX classification for an Incident."""
    members = members_for_incident(db, inc.id)
    if not members:
        members = [_fallback_member_from_incident(inc)]
    eonet_refs = event_matches_for_incident(db, inc, members)
    stage = "provisional" if inc.status == "ACTIVE" else "closed"
    return predict_for_members(
        db,
        members,
        stage=stage,
        cluster_key=inc.incident_code,
        incident_id=inc.id,
        persist=persist,
        registry=registry,
        eonet_refs=eonet_refs,
    )


def ingest_live_batch(
    db: Session,
    members: list[Member],
    *,
    advance_to: datetime | None = None,
    registry: MLModelRegistry = ml_registry,
) -> dict:
    """Ingest incoming observations into cached LiveStore with DB weather context."""
    grid, _ = load_grid(db)
    with registry._lock:
        store = registry.get_live_store()
        before_seq = store.db.execute("SELECT coalesce(max(seq), 0) FROM alerts").fetchone()[0]
        timing = store.apply(members, advance_to=advance_to, grid=grid)
        state_path = registry.live_state_path or registry.resolve_live_state_path()
    emitted = updates(state_path, int(before_seq), 500)
    return {
        "timing": timing,
        "emitted": emitted,
        "next_cursor": emitted[-1]["seq"] if emitted else int(before_seq),
    }


def fetch_live_alerts(
    after: int = 0,
    limit: int = 100,
    *,
    registry: MLModelRegistry = ml_registry,
) -> dict:
    registry.ensure_initialized()
    state_path = registry.live_state_path or registry.resolve_live_state_path()
    try:
        items = updates(state_path, after, limit)
    except sqlite3.OperationalError as exc:
        raise RuntimeError("Live alert store temporarily unavailable") from exc
    return {
        "items": items,
        "next_cursor": items[-1]["seq"] if items else after,
    }


def list_prediction_history(
    db: Session, incident_id: int | None = None, limit: int = 100
) -> list[MLPrediction]:
    stmt = select(MLPrediction)
    if incident_id is not None:
        stmt = stmt.where(MLPrediction.incident_id == incident_id)
    return db.execute(stmt.order_by(MLPrediction.id.desc()).limit(limit)).scalars().all()
