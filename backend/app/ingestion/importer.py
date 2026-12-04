from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from collections import Counter
from pathlib import Path

from shapely.geometry import Point
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.ingestion.parsers import (
    is_null_value,
    normalize_priority,
    parse_confidence,
    parse_eonet_geojson_geometry,
    parse_geofence_polygon_latlon,
    parse_optional_frp,
    parse_timestamp_utc,
    validate_lat_lon,
)
from app.models import (
    EonetEvent,
    Geofence,
    ImportBatch,
    QuarantinedRecord,
    ThermalDetection,
    UavDepot,
    WindTerrainGrid,
)

FIRMS_FILENAME = "firms_thermal_detections_15000.csv"
EONET_FILENAME = "eonet_curated_events_5000.json"
WIND_FILENAME = "wind_and_terrain_grid_6000.csv"
GEOFENCES_FILENAME = "geofences_and_uav_depots.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _find_zip_member(zf: zipfile.ZipFile, target_name: str) -> str | None:
    for name in zf.namelist():
        if Path(name).name == target_name:
            return name
    return None


def _already_imported(db: Session, file_name: str, file_hash: str) -> ImportBatch | None:
    stmt = select(ImportBatch).where(
        ImportBatch.file_name == file_name,
        ImportBatch.file_hash == file_hash,
        ImportBatch.status == "completed",
    )
    return db.execute(stmt).scalar_one_or_none()


def import_firms_bytes(
    db: Session,
    raw_bytes: bytes,
    source_archive: str,
    file_name: str = FIRMS_FILENAME,
    settings: Settings | None = None,
) -> ImportBatch:
    cfg = settings or get_settings()
    file_hash = sha256_bytes(raw_bytes)
    existing = _already_imported(db, file_name, file_hash)
    if existing is not None:
        return existing

    batch = ImportBatch(
        source_archive=source_archive,
        file_name=file_name,
        file_hash=file_hash,
        status="completed",
    )
    db.add(batch)
    db.flush()

    existing_ids = set(db.execute(select(ThermalDetection.detection_id)).scalars().all())
    seen_in_file: set[str] = set()
    reasons: Counter[str] = Counter()

    text_stream = io.StringIO(raw_bytes.decode("utf-8-sig"))
    reader = csv.DictReader(text_stream)

    total = valid = partial = duplicates = rejected = 0
    to_insert: list[ThermalDetection] = []
    quarantine_rows: list[QuarantinedRecord] = []

    for row_idx, row in enumerate(reader, start=1):
        total += 1
        det_id_raw = row.get("detection_id")
        if is_null_value(det_id_raw):
            rejected += 1
            reasons["missing_detection_id"] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=row_idx,
                    natural_key=None,
                    reason="missing_detection_id",
                    raw_payload=dict(row),
                )
            )
            continue

        det_id = str(det_id_raw).strip()
        if det_id in seen_in_file or det_id in existing_ids:
            duplicates += 1
            continue

        try:
            lat, lon = validate_lat_lon(row.get("latitude"), row.get("longitude"))
            acq_time = parse_timestamp_utc(row.get("acq_time"))
            frp_mw = parse_optional_frp(row.get("frp_mw"))
            conf_raw, conf_level, conf_pct = parse_confidence(row.get("confidence"), cfg)
        except ValueError as exc:
            rejected += 1
            reason = str(exc)
            reasons[reason] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=row_idx,
                    natural_key=det_id,
                    reason=reason,
                    raw_payload=dict(row),
                )
            )
            continue

        seen_in_file.add(det_id)
        sat_raw = row.get("satellite")
        satellite = None if is_null_value(sat_raw) else str(sat_raw).strip()
        dn_raw = row.get("daynight")
        daynight = None if is_null_value(dn_raw) else str(dn_raw).strip().upper()

        row_is_partial = (
            frp_mw is None
            or conf_level is None
            or satellite is None
            or satellite.upper() == "UNKNOWN"
            or daynight is None
        )
        if row_is_partial:
            partial += 1
        else:
            valid += 1

        to_insert.append(
            ThermalDetection(
                detection_id=det_id,
                batch_id=batch.id,
                source="firms_offline",
                latitude=lat,
                longitude=lon,
                geom=Point(lon, lat),
                acq_time=acq_time,
                acq_time_raw=str(row.get("acq_time")),
                frp_mw=frp_mw,
                confidence_raw=conf_raw,
                confidence_level=conf_level,
                confidence_pct=conf_pct,
                satellite=satellite,
                daynight=daynight,
                is_partial=row_is_partial,
                raw_payload=dict(row),
            )
        )

    db.add_all(to_insert)
    db.add_all(quarantine_rows)

    batch.total_rows = total
    batch.valid_rows = valid
    batch.partial_rows = partial
    batch.duplicate_rows = duplicates
    batch.rejected_rows = rejected
    batch.rejection_reasons = dict(reasons)
    db.commit()
    db.refresh(batch)
    return batch


def import_eonet_bytes(
    db: Session,
    raw_bytes: bytes,
    source_archive: str,
    file_name: str = EONET_FILENAME,
) -> ImportBatch:
    file_hash = sha256_bytes(raw_bytes)
    existing = _already_imported(db, file_name, file_hash)
    if existing is not None:
        return existing

    batch = ImportBatch(
        source_archive=source_archive,
        file_name=file_name,
        file_hash=file_hash,
        status="completed",
    )
    db.add(batch)
    db.flush()

    payload = json.loads(raw_bytes.decode("utf-8"))
    events = payload.get("events", payload) if isinstance(payload, dict) else payload

    existing_ids = set(db.execute(select(EonetEvent.event_id)).scalars().all())
    seen_in_file: set[str] = set()
    reasons: Counter[str] = Counter()
    total = valid = partial = duplicates = rejected = 0
    to_insert: list[EonetEvent] = []
    quarantine_rows: list[QuarantinedRecord] = []

    for idx, item in enumerate(events, start=1):
        total += 1
        event_id = item.get("id") or item.get("event_id")
        if is_null_value(event_id):
            rejected += 1
            reasons["missing_event_id"] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=idx,
                    natural_key=None,
                    reason="missing_event_id",
                    raw_payload=item,
                )
            )
            continue

        event_id = str(event_id).strip()
        if event_id in seen_in_file or event_id in existing_ids:
            duplicates += 1
            continue

        # Extract category
        category = item.get("category")
        if not category and isinstance(item.get("categories"), list) and item["categories"]:
            first_cat = item["categories"][0]
            category = (
                first_cat.get("id") or first_cat.get("title")
                if isinstance(first_cat, dict)
                else str(first_cat)
            )
        if is_null_value(category):
            category = "unknown"

        # Extract geometry (either single `geometry` dict or `geometries` list)
        geom_entry = item.get("geometry")
        if isinstance(geom_entry, list):
            geom_entry = geom_entry[-1] if geom_entry else None
        if not geom_entry and isinstance(item.get("geometries"), list) and item["geometries"]:
            geom_entry = item["geometries"][-1]

        if not isinstance(geom_entry, dict):
            rejected += 1
            reasons["missing_geometry"] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=idx,
                    natural_key=event_id,
                    reason="missing_geometry",
                    raw_payload=item,
                )
            )
            continue

        # Normalize either GeoJSON geometry directly or EONET {date, type, coordinates}
        geojson_dict = (
            geom_entry
            if "type" in geom_entry and "coordinates" in geom_entry
            else geom_entry.get("geometry", geom_entry)
        )
        try:
            geom = parse_eonet_geojson_geometry(geojson_dict)
            raw_date = geom_entry.get("date") or item.get("date") or item.get("closed")
            event_date = parse_timestamp_utc(raw_date) if not is_null_value(raw_date) else None
        except ValueError as exc:
            rejected += 1
            reason = str(exc)
            reasons[reason] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=idx,
                    natural_key=event_id,
                    reason=reason,
                    raw_payload=item,
                )
            )
            continue

        seen_in_file.add(event_id)
        geom_type = geom.geom_type
        # Only polygons from verified sources like EONET are "verified" boundaries;
        # points are point estimates, never verified perimeters.
        boundary_status = "verified" if "Polygon" in geom_type else "estimated"
        if event_date is None:
            partial += 1
        else:
            valid += 1

        to_insert.append(
            EonetEvent(
                event_id=event_id,
                batch_id=batch.id,
                title=str(item.get("title") or event_id),
                category=str(category),
                event_date=event_date,
                geometry_type=geom_type,
                geom=geom,
                boundary_status=boundary_status,
                raw_payload=item,
            )
        )

    db.add_all(to_insert)
    db.add_all(quarantine_rows)
    batch.total_rows = total
    batch.valid_rows = valid
    batch.partial_rows = partial
    batch.duplicate_rows = duplicates
    batch.rejected_rows = rejected
    batch.rejection_reasons = dict(reasons)
    db.commit()
    db.refresh(batch)
    return batch


def import_wind_grid_bytes(
    db: Session,
    raw_bytes: bytes,
    source_archive: str,
    file_name: str = WIND_FILENAME,
) -> ImportBatch:
    file_hash = sha256_bytes(raw_bytes)
    existing = _already_imported(db, file_name, file_hash)
    if existing is not None:
        return existing

    batch = ImportBatch(
        source_archive=source_archive,
        file_name=file_name,
        file_hash=file_hash,
        status="completed",
    )
    db.add(batch)
    db.flush()

    existing_keys = set(
        db.execute(select(WindTerrainGrid.grid_id, WindTerrainGrid.timestamp)).all()
    )
    # Normalize existing_keys timestamps to UTC naive/aware comparison
    existing_norm = {(gid, ts.isoformat()) for gid, ts in existing_keys}
    seen_in_file: set[tuple[str, str]] = set()
    reasons: Counter[str] = Counter()

    text_stream = io.StringIO(raw_bytes.decode("utf-8-sig"))
    reader = csv.DictReader(text_stream)

    total = valid = duplicates = rejected = 0
    to_insert: list[WindTerrainGrid] = []
    quarantine_rows: list[QuarantinedRecord] = []

    for idx, row in enumerate(reader, start=1):
        total += 1
        grid_id_raw = row.get("grid_id")
        if is_null_value(grid_id_raw):
            rejected += 1
            reasons["missing_grid_id"] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=idx,
                    natural_key=None,
                    reason="missing_grid_id",
                    raw_payload=dict(row),
                )
            )
            continue

        grid_id = str(grid_id_raw).strip()
        try:
            lat, lon = validate_lat_lon(row.get("lat"), row.get("lon"))
            ts = parse_timestamp_utc(row.get("timestamp"))
            wind_speed = float(row["wind_speed_kmh"])
            wind_bearing = float(row["wind_bearing_deg"]) % 360.0
            slope = float(row["terrain_slope_deg"])
            dryness = float(row["fuel_dryness_index"])
            if wind_speed < 0 or slope < 0 or dryness < 0:
                raise ValueError("negative_environmental_value")
        except (KeyError, TypeError, ValueError) as exc:
            rejected += 1
            reason = str(exc) if isinstance(exc, ValueError) else "missing_environmental_field"
            reasons[reason] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=idx,
                    natural_key=grid_id,
                    reason=reason,
                    raw_payload=dict(row),
                )
            )
            continue

        key = (grid_id, ts.isoformat())
        if key in seen_in_file or key in existing_norm:
            duplicates += 1
            continue
        seen_in_file.add(key)
        valid += 1

        to_insert.append(
            WindTerrainGrid(
                grid_id=grid_id,
                batch_id=batch.id,
                latitude=lat,
                longitude=lon,
                geom=Point(lon, lat),
                timestamp=ts,
                wind_speed_kmh=wind_speed,
                wind_bearing_deg=wind_bearing,
                terrain_slope_deg=slope,
                fuel_dryness_index=dryness,
                is_override=False,
                raw_payload=dict(row),
            )
        )

    db.add_all(to_insert)
    db.add_all(quarantine_rows)
    batch.total_rows = total
    batch.valid_rows = valid
    batch.partial_rows = 0
    batch.duplicate_rows = duplicates
    batch.rejected_rows = rejected
    batch.rejection_reasons = dict(reasons)
    db.commit()
    db.refresh(batch)
    return batch


def import_geofences_depots_bytes(
    db: Session,
    raw_bytes: bytes,
    source_archive: str,
    file_name: str = GEOFENCES_FILENAME,
) -> ImportBatch:
    file_hash = sha256_bytes(raw_bytes)
    existing = _already_imported(db, file_name, file_hash)
    if existing is not None:
        return existing

    batch = ImportBatch(
        source_archive=source_archive,
        file_name=file_name,
        file_hash=file_hash,
        status="completed",
    )
    db.add(batch)
    db.flush()

    payload = json.loads(raw_bytes.decode("utf-8"))
    geofences_raw = (
        payload.get("protected_geofences")
        or payload.get("geofences")
        or []
    )
    depots_raw = payload.get("uav_depots") or payload.get("depots") or []

    existing_zones = set(db.execute(select(Geofence.zone_id)).scalars().all())
    existing_depots = set(db.execute(select(UavDepot.depot_id)).scalars().all())
    seen_zones: set[str] = set()
    seen_depots: set[str] = set()

    reasons: Counter[str] = Counter()
    total = valid = duplicates = rejected = 0
    geofence_objs: list[Geofence] = []
    depot_objs: list[UavDepot] = []
    quarantine_rows: list[QuarantinedRecord] = []

    for idx, gf in enumerate(geofences_raw, start=1):
        total += 1
        zone_id = str(gf.get("zone_id") or "").strip()
        if not zone_id:
            rejected += 1
            reasons["missing_zone_id"] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=idx,
                    natural_key=None,
                    reason="missing_zone_id",
                    raw_payload=gf,
                )
            )
            continue
        if zone_id in seen_zones or zone_id in existing_zones:
            duplicates += 1
            continue

        try:
            poly = parse_geofence_polygon_latlon(gf.get("polygon"))
        except ValueError as exc:
            rejected += 1
            reason = str(exc)
            reasons[reason] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=idx,
                    natural_key=zone_id,
                    reason=reason,
                    raw_payload=gf,
                )
            )
            continue

        seen_zones.add(zone_id)
        valid += 1
        prio_str, prio_rank = normalize_priority(gf.get("priority"))
        geofence_objs.append(
            Geofence(
                zone_id=zone_id,
                batch_id=batch.id,
                name=str(gf.get("name") or zone_id),
                category=str(gf.get("category") or "protected_zone"),
                priority=prio_str,
                priority_rank=prio_rank,
                geom=poly,
                raw_payload=gf,
            )
        )

    for idx, dep in enumerate(depots_raw, start=1):
        total += 1
        depot_id = str(dep.get("depot_id") or "").strip()
        if not depot_id:
            rejected += 1
            reasons["missing_depot_id"] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=idx,
                    natural_key=None,
                    reason="missing_depot_id",
                    raw_payload=dep,
                )
            )
            continue
        if depot_id in seen_depots or depot_id in existing_depots:
            duplicates += 1
            continue

        try:
            lat, lon = validate_lat_lon(dep.get("lat"), dep.get("lon"))
            depot_objs.append(
                UavDepot(
                    depot_id=depot_id,
                    batch_id=batch.id,
                    name=str(dep.get("name") or depot_id),
                    latitude=lat,
                    longitude=lon,
                    geom=Point(lon, lat),
                    uav_model=str(dep.get("uav_model") or "OEW-Recon-1"),
                    max_battery_min=float(dep["max_battery_min"]),
                    cruise_airspeed_kmh=float(dep["cruise_airspeed_kmh"]),
                    sensor_swath_m=float(dep["sensor_swath_m"]),
                    max_safe_wind_kmh=float(dep["max_safe_wind_kmh"]),
                    mandatory_rtb_reserve_pct=float(dep["mandatory_rtb_reserve_pct"]),
                    raw_payload=dep,
                )
            )
        except (KeyError, TypeError, ValueError) as exc:
            rejected += 1
            reason = str(exc) if isinstance(exc, ValueError) else "invalid_depot_fields"
            reasons[reason] += 1
            quarantine_rows.append(
                QuarantinedRecord(
                    batch_id=batch.id,
                    source_file=file_name,
                    row_number=idx,
                    natural_key=depot_id,
                    reason=reason,
                    raw_payload=dep,
                )
            )
            continue

        seen_depots.add(depot_id)
        valid += 1

    db.add_all(geofence_objs)
    db.add_all(depot_objs)
    db.add_all(quarantine_rows)
    batch.total_rows = total
    batch.valid_rows = valid
    batch.partial_rows = 0
    batch.duplicate_rows = duplicates
    batch.rejected_rows = rejected
    batch.rejection_reasons = dict(reasons)
    db.commit()
    db.refresh(batch)
    return batch


def import_dataset_zip(
    db: Session,
    zip_path: str | Path | None = None,
    settings: Settings | None = None,
) -> list[ImportBatch]:
    cfg = settings or get_settings()
    resolved_path = Path(zip_path or cfg.DATASET_ZIP_PATH)
    if not resolved_path.exists():
        raise FileNotFoundError(
            f"Mentor dataset archive not found at '{resolved_path}'. "
            "Place track2_earthwatch.zip there; OEW never invents replacement data."
        )

    batches: list[ImportBatch] = []
    archive_name = resolved_path.name
    with zipfile.ZipFile(resolved_path, "r") as zf:
        if member := _find_zip_member(zf, FIRMS_FILENAME):
            batches.append(
                import_firms_bytes(db, zf.read(member), archive_name, FIRMS_FILENAME, cfg)
            )
        if member := _find_zip_member(zf, EONET_FILENAME):
            batches.append(import_eonet_bytes(db, zf.read(member), archive_name, EONET_FILENAME))
        if member := _find_zip_member(zf, WIND_FILENAME):
            batches.append(import_wind_grid_bytes(db, zf.read(member), archive_name, WIND_FILENAME))
        if member := _find_zip_member(zf, GEOFENCES_FILENAME):
            batches.append(
                import_geofences_depots_bytes(db, zf.read(member), archive_name, GEOFENCES_FILENAME)
            )
    return batches
