from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from shapely.geometry import mapping
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.realtime import response_cache
from app.core.security import require_roles
from app.db.session import get_db
from app.models import (
    EonetEvent,
    Geofence,
    ImportBatch,
    QuarantinedRecord,
    ThermalDetection,
    UavDepot,
    WindTerrainGrid,
)
from app.schemas.phase1 import (
    EonetEventListResponse,
    EonetEventOut,
    GeofenceOut,
    HealthResponse,
    ImportBatchOut,
    ImportReportResponse,
    QuarantinedRecordOut,
    ThermalDetectionListResponse,
    ThermalDetectionOut,
    UavDepotOut,
    WindTerrainListResponse,
    WindTerrainOut,
)

router = APIRouter(tags=["phase1-data"])
_require_admin = require_roles("ADMIN")
_require_ops = require_roles("ADMIN", "EMERGENCY_TEAM")

_CONF_RANK = {"low": 1, "nominal": 2, "high": 3}


def _parse_bbox(bbox: str | None) -> tuple[float, float, float, float] | None:
    if not bbox:
        return None
    parts = [p.strip() for p in bbox.split(",")]
    if len(parts) != 4:
        raise HTTPException(status_code=422, detail="bbox must be min_lon,min_lat,max_lon,max_lat")
    try:
        min_lon, min_lat, max_lon, max_lat = (float(p) for p in parts)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="bbox values must be numeric") from exc
    if min_lon > max_lon or min_lat > max_lat:
        raise HTTPException(
            status_code=422, detail="bbox min coordinates must be <= max coordinates"
        )
    return min_lon, min_lat, max_lon, max_lat


@router.get("/health", response_model=HealthResponse)
def get_health(db: Session = Depends(get_db)) -> HealthResponse:
    cfg = get_settings()
    dialect_name = db.bind.dialect.name if db.bind is not None else "unknown"
    postgis_enabled = False
    if dialect_name == "postgresql":
        try:
            ver = db.execute(text("SELECT PostGIS_Version()")).scalar()
            postgis_enabled = bool(ver)
        except Exception:
            postgis_enabled = False

    counts = {
        "detections": db.execute(select(func.count(ThermalDetection.id))).scalar() or 0,
        "eonet_events": db.execute(select(func.count(EonetEvent.id))).scalar() or 0,
        "wind_grid": db.execute(select(func.count(WindTerrainGrid.id))).scalar() or 0,
        "geofences": db.execute(select(func.count(Geofence.id))).scalar() or 0,
        "depots": db.execute(select(func.count(UavDepot.id))).scalar() or 0,
        "quarantined": db.execute(select(func.count(QuarantinedRecord.id))).scalar() or 0,
    }
    return HealthResponse(
        status="ok",
        database=dialect_name,
        postgis_enabled=postgis_enabled,
        dataset_zip_present=Path(cfg.DATASET_ZIP_PATH).exists(),
        counts=counts,
    )


@router.get(
    "/detections",
    response_model=ThermalDetectionListResponse,
    dependencies=[Depends(_require_ops)],
)
def list_detections(
    bbox: str | None = Query(default=None, description="min_lon,min_lat,max_lon,max_lat"),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    satellite: str | None = Query(default=None),
    min_confidence: str | None = Query(
        default=None, description="Numeric 0-100 or categorical low/nominal/high"
    ),
    classification: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ThermalDetectionListResponse:
    stmt = select(ThermalDetection)

    if parsed_bbox := _parse_bbox(bbox):
        min_lon, min_lat, max_lon, max_lat = parsed_bbox
        stmt = stmt.where(
            ThermalDetection.longitude >= min_lon,
            ThermalDetection.longitude <= max_lon,
            ThermalDetection.latitude >= min_lat,
            ThermalDetection.latitude <= max_lat,
        )
    if start_time is not None:
        stmt = stmt.where(ThermalDetection.acq_time >= start_time)
    if end_time is not None:
        stmt = stmt.where(ThermalDetection.acq_time <= end_time)
    if satellite is not None:
        stmt = stmt.where(ThermalDetection.satellite == satellite)
    if classification is not None:
        stmt = stmt.where(ThermalDetection.classification == classification)
    if min_confidence is not None:
        lower = min_confidence.strip().lower()
        if lower in _CONF_RANK:
            min_rank = _CONF_RANK[lower]
            allowed = [k for k, v in _CONF_RANK.items() if v >= min_rank]
            stmt = stmt.where(ThermalDetection.confidence_level.in_(allowed))
        else:
            try:
                pct_val = float(min_confidence)
            except ValueError as exc:
                raise HTTPException(
                    status_code=422, detail="min_confidence must be 0-100 or low/nominal/high"
                ) from exc
            stmt = stmt.where(ThermalDetection.confidence_pct >= pct_val)

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
    rows = (
        db.execute(
            stmt.order_by(ThermalDetection.acq_time.asc(), ThermalDetection.id.asc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    items = [
        ThermalDetectionOut(
            id=r.id,
            detection_id=r.detection_id,
            source=r.source,
            latitude=r.latitude,
            longitude=r.longitude,
            acq_time=r.acq_time,
            frp_mw=r.frp_mw,
            confidence_raw=r.confidence_raw,
            confidence_level=r.confidence_level,
            confidence_pct=r.confidence_pct,
            satellite=r.satellite,
            daynight=r.daynight,
            is_partial=r.is_partial,
            classification=r.classification,
            classification_score=r.classification_score,
            classification_reasons=r.classification_reasons,
            incident_id=r.incident_id,
        )
        for r in rows
    ]
    return ThermalDetectionListResponse(total=total, limit=limit, offset=offset, items=items)


@router.get(
    "/events",
    response_model=EonetEventListResponse,
    dependencies=[Depends(_require_ops)],
)
def list_events(
    category: str | None = Query(default=None),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> EonetEventListResponse:
    stmt = select(EonetEvent)
    if category is not None:
        stmt = stmt.where(EonetEvent.category == category)
    if start_time is not None:
        stmt = stmt.where(EonetEvent.event_date >= start_time)
    if end_time is not None:
        stmt = stmt.where(EonetEvent.event_date <= end_time)

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
    rows = (
        db.execute(stmt.order_by(EonetEvent.id.asc()).offset(offset).limit(limit)).scalars().all()
    )
    items = [
        EonetEventOut(
            id=r.id,
            event_id=r.event_id,
            title=r.title,
            category=r.category,
            event_date=r.event_date,
            geometry_type=r.geometry_type,
            boundary_status=r.boundary_status,
            geometry=mapping(r.geom),
        )
        for r in rows
    ]
    return EonetEventListResponse(total=total, limit=limit, offset=offset, items=items)


@router.get(
    "/wind-grid",
    response_model=WindTerrainListResponse,
    dependencies=[Depends(_require_ops)],
)
def list_wind_grid(
    grid_id: str | None = Query(default=None),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=6000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> WindTerrainListResponse:
    stmt = select(WindTerrainGrid)
    if grid_id is not None:
        stmt = stmt.where(WindTerrainGrid.grid_id == grid_id)
    if start_time is not None:
        stmt = stmt.where(WindTerrainGrid.timestamp >= start_time)
    if end_time is not None:
        stmt = stmt.where(WindTerrainGrid.timestamp <= end_time)

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
    rows = (
        db.execute(
            stmt.order_by(WindTerrainGrid.timestamp.asc(), WindTerrainGrid.grid_id.asc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    items = [
        WindTerrainOut(
            id=r.id,
            grid_id=r.grid_id,
            latitude=r.latitude,
            longitude=r.longitude,
            timestamp=r.timestamp,
            wind_speed_kmh=r.wind_speed_kmh,
            wind_bearing_deg=r.wind_bearing_deg,
            terrain_slope_deg=r.terrain_slope_deg,
            fuel_dryness_index=r.fuel_dryness_index,
            is_override=r.is_override,
        )
        for r in rows
    ]
    return WindTerrainListResponse(total=total, limit=limit, offset=offset, items=items)


@router.get(
    "/geofences",
    response_model=list[GeofenceOut],
    dependencies=[Depends(_require_ops)],
)
def list_geofences(db: Session = Depends(get_db)) -> list[GeofenceOut]:
    cached = response_cache.get("phase1:geofences")
    if cached is not None:
        return cached
    rows = (
        db.execute(select(Geofence).order_by(Geofence.priority_rank.asc(), Geofence.id.asc()))
        .scalars()
        .all()
    )
    out = [
        GeofenceOut(
            id=r.id,
            zone_id=r.zone_id,
            name=r.name,
            category=r.category,
            priority=r.priority,
            priority_rank=r.priority_rank,
            geometry=mapping(r.geom),
        )
        for r in rows
    ]
    response_cache.set("phase1:geofences", out, ttl_seconds=15.0)
    return out


@router.get(
    "/depots",
    response_model=list[UavDepotOut],
    dependencies=[Depends(_require_admin)],
)
def list_depots(db: Session = Depends(get_db)) -> list[UavDepotOut]:
    cached = response_cache.get("phase1:depots")
    if cached is not None:
        return cached
    rows = db.execute(select(UavDepot).order_by(UavDepot.id.asc())).scalars().all()
    out = [
        UavDepotOut(
            id=r.id,
            depot_id=r.depot_id,
            name=r.name,
            latitude=r.latitude,
            longitude=r.longitude,
            uav_model=r.uav_model,
            max_battery_min=r.max_battery_min,
            cruise_airspeed_kmh=r.cruise_airspeed_kmh,
            sensor_swath_m=r.sensor_swath_m,
            max_safe_wind_kmh=r.max_safe_wind_kmh,
            mandatory_rtb_reserve_pct=r.mandatory_rtb_reserve_pct,
        )
        for r in rows
    ]
    response_cache.set("phase1:depots", out, ttl_seconds=15.0)
    return out


@router.get(
    "/import-reports",
    response_model=ImportReportResponse,
    dependencies=[Depends(_require_admin)],
)
def list_import_reports(
    quarantine_limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> ImportReportResponse:
    batches = db.execute(select(ImportBatch).order_by(ImportBatch.id.desc())).scalars().all()
    total_q = db.execute(select(func.count(QuarantinedRecord.id))).scalar() or 0
    quarantine = (
        db.execute(
            select(QuarantinedRecord).order_by(QuarantinedRecord.id.asc()).limit(quarantine_limit)
        )
        .scalars()
        .all()
    )
    return ImportReportResponse(
        batches=[
            ImportBatchOut(
                id=b.id,
                source_archive=b.source_archive,
                file_name=b.file_name,
                file_hash=b.file_hash,
                status=b.status,
                total_rows=b.total_rows,
                valid_rows=b.valid_rows,
                partial_rows=b.partial_rows,
                duplicate_rows=b.duplicate_rows,
                rejected_rows=b.rejected_rows,
                rejection_reasons=b.rejection_reasons,
                created_at=b.created_at,
            )
            for b in batches
        ],
        quarantined_sample=[
            QuarantinedRecordOut(
                id=q.id,
                batch_id=q.batch_id,
                source_file=q.source_file,
                row_number=q.row_number,
                natural_key=q.natural_key,
                reason=q.reason,
                raw_payload=q.raw_payload,
                created_at=q.created_at,
            )
            for q in quarantine
        ],
        total_quarantined=total_q,
    )
