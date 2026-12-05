"""RBAC-protected FastAPI endpoints for OEW ML feature extraction, prediction, audit, and live alerts."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import require_roles
from app.db.session import get_db
from app.ml.audit import prepare as prepare_audit
from app.ml.audit import publish as publish_audit
from app.ml.features import EnvironmentFeatures, Geography, Member, Thermal
from app.ml.history.records import member as normalize_member
from app.ml.lifecycle import ml_registry
from app.ml.normalize import Invalid
from app.ml.service import (
    extract_incident_features,
    fetch_live_alerts,
    ingest_live_batch,
    list_prediction_history,
    predict_for_incident,
    predict_for_members,
)
from app.models import Incident
from app.schemas.ml import (
    LiveAlertOut,
    LiveAlertsOut,
    LiveIncidentProjection,
    LiveIngestRequest,
    LiveIngestResponse,
    MLAuditRequest,
    MLAuditResponse,
    MLClassificationOut,
    MLIncidentFeaturesOut,
    MLMemberInput,
    MLPredictionLogOut,
    MLPredictRequest,
    MLPredictResponse,
    MLStatusOut,
)

router = APIRouter(tags=["ml-intelligence"])
_require_admin = require_roles("ADMIN")
_require_ops = require_roles("ADMIN", "EMERGENCY_TEAM")


def _to_members(inputs: list[MLMemberInput]) -> list[Member]:
    out: list[Member] = []
    for idx, item in enumerate(inputs):
        raw = {
            "detection_id": item.detection_id,
            "latitude": item.latitude,
            "longitude": item.longitude,
            "acq_time": item.acq_time,
            "frp_mw": item.frp_mw,
            "confidence": item.confidence,
            "daynight": item.daynight,
            "satellite": item.satellite,
        }
        try:
            out.append(normalize_member(raw, key=idx))
        except Invalid as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return out


def common_incident_projection(item: dict) -> LiveIncidentProjection | None:
    """Project a LiveStore alert into the common ML incident/feature schema."""
    if item.get("stage") == "merged":
        return None
    values = item["features"]
    thermal = Thermal.model_validate({k: values[k] for k in Thermal.model_fields})
    environment = EnvironmentFeatures.model_validate(
        {k: values.get(k) for k in EnvironmentFeatures.model_fields}
    )
    probabilities = item.get("probabilities")
    predicted_label = (
        max(probabilities.items(), key=lambda pair: pair[1])[0]
        if isinstance(probabilities, dict) and probabilities
        else None
    )
    return LiveIncidentProjection(
        incident_id=f"live:{item['cluster_id']}",
        cluster_id=str(item["cluster_id"]),
        status=str(item.get("status", "candidate")),
        center=(thermal.centroid_lon, thermal.centroid_lat),
        bbox=list(
            item.get(
                "bbox",
                [
                    thermal.centroid_lon,
                    thermal.centroid_lat,
                    thermal.centroid_lon,
                    thermal.centroid_lat,
                ],
            )
        ),
        first_at=str(item.get("first_at", item["observation_time"])),
        last_at=str(item.get("last_at", item["observation_time"])),
        detection_count=thermal.detection_count,
        classification=MLClassificationOut(
            status="model_output" if probabilities is not None else "not_trained",
            label=predicted_label,
            probabilities=probabilities,
            model_version=item.get("model_version"),
        ),
        thermal=thermal,
        environment=environment,
        geography=Geography(),
        prototype=item.get("prototype", {}),
    )


@router.get("/ml/status", response_model=MLStatusOut, dependencies=[Depends(_require_ops)])
def get_ml_status() -> MLStatusOut:
    """Return cached ONNX model, LiveStore, and feature-schema status."""
    return MLStatusOut(**ml_registry.status())


@router.get(
    "/ml/incidents/{incident_id}/features",
    response_model=MLIncidentFeaturesOut,
    dependencies=[Depends(_require_ops)],
)
def get_incident_ml_features(
    incident_id: int, db: Session = Depends(get_db)
) -> MLIncidentFeaturesOut:
    """Extract canonical `cluster-close-v1` features & observation support for an incident."""
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    extracted = extract_incident_features(db, inc)
    pred = predict_for_incident(db, inc, persist=False, registry=ml_registry)
    return MLIncidentFeaturesOut(
        incident_id=inc.id,
        incident_code=inc.incident_code,
        thermal=extracted["thermal"],
        environment=extracted["environment"],
        geography=extracted["geography"],
        missing_fields=extracted["missing_fields"],
        grid_reference=extracted["grid_reference"],
        classification=MLClassificationOut(**pred["classification"]),
        prototype=pred["prototype"],
        eonet_matches=extracted["eonet_matches"],
    )


@router.post("/ml/predict", response_model=MLPredictResponse, dependencies=[Depends(_require_ops)])
def run_ml_prediction(req: MLPredictRequest, db: Session = Depends(get_db)) -> MLPredictResponse:
    """Run cached ML inference on either an existing incident or raw thermal observations."""
    if req.incident_id is None and not req.members:
        raise HTTPException(
            status_code=422, detail="Provide either incident_id or non-empty members list"
        )
    if req.incident_id is not None:
        inc = db.get(Incident, req.incident_id)
        if inc is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        res = predict_for_incident(db, inc, persist=req.persist, registry=ml_registry)
    else:
        members = _to_members(req.members or [])
        res = predict_for_members(
            db,
            members,
            stage=req.stage,
            cluster_key=f"adhoc:{members[0].detection_id}",
            persist=req.persist,
            registry=ml_registry,
        )
    return MLPredictResponse(
        prediction_id=res["prediction_id"],
        incident_id=res["incident_id"],
        cluster_key=res["cluster_key"],
        schema_version=res["schema_version"],
        stage=res["stage"],
        classification=MLClassificationOut(**res["classification"]),
        prototype=res["prototype"],
        missing_fields=res["missing_fields"],
        latency_ms=res["latency_ms"],
    )


@router.get(
    "/ml/predictions",
    response_model=list[MLPredictionLogOut],
    dependencies=[Depends(_require_ops)],
)
def get_ml_predictions(
    incident_id: int | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[MLPredictionLogOut]:
    rows = list_prediction_history(db, incident_id=incident_id, limit=limit)
    return [
        MLPredictionLogOut(
            id=r.id,
            incident_id=r.incident_id,
            cluster_key=r.cluster_key,
            schema_version=r.schema_version,
            model_version=r.model_version,
            inference_status=r.inference_status,
            predicted_label=r.predicted_label,
            probabilities=r.probabilities,
            prototype_score=r.prototype_score,
            prototype_components=r.prototype_components,
            missing_fields=r.missing_fields,
            latency_ms=r.latency_ms,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/ml/audit", response_model=MLAuditResponse, dependencies=[Depends(_require_admin)])
def run_ml_dataset_audit(req: MLAuditRequest, db: Session = Depends(get_db)) -> MLAuditResponse:
    """Compute ML dataset readiness and quality audit across stored incidents."""
    bundle = prepare_audit(db, incident_ids=req.incident_ids)
    published_dir: str | None = None
    if req.publish:
        export_root = Path(get_settings().ML_REPORT_DIR) / "exports"
        published_dir = str(publish_audit(bundle, export_root))
    return MLAuditResponse(
        readiness=bundle["readiness"],
        clusters_audited=len(bundle["rows"]),
        matches_count=len(bundle["matches"]),
        published_dir=published_dir,
    )


@router.post(
    "/ml/live/ingest",
    response_model=LiveIngestResponse,
    dependencies=[Depends(_require_admin)],
)
def ingest_ml_live_detections(
    req: LiveIngestRequest, db: Session = Depends(get_db)
) -> LiveIngestResponse:
    """Feed detections or advance watermark on the cached incremental LiveStore."""
    if not req.members and req.advance_to is None:
        raise HTTPException(status_code=422, detail="Provide members and/or advance_to timestamp")
    members = _to_members(req.members) if req.members else []
    try:
        res = ingest_live_batch(db, members, advance_to=req.advance_to, registry=ml_registry)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    out_items = [
        LiveAlertOut(**item, incident=common_incident_projection(item)) for item in res["emitted"]
    ]
    return LiveIngestResponse(
        timing=res["timing"],
        emitted_count=len(out_items),
        next_cursor=res["next_cursor"],
        items=out_items,
    )


@router.get("/live/alerts", response_model=LiveAlertsOut, dependencies=[Depends(_require_ops)])
def get_live_ml_alerts(
    after: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
) -> LiveAlertsOut:
    """Cursor-paginated incremental ML provisional/closed alert stream."""
    try:
        res = fetch_live_alerts(after=after, limit=limit, registry=ml_registry)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return LiveAlertsOut(
        items=[
            LiveAlertOut(**item, incident=common_incident_projection(item)) for item in res["items"]
        ],
        next_cursor=res["next_cursor"],
    )
