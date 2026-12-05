from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from app.api.v1 import api_router
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.ml.lifecycle import ml_registry


def _ensure_safe_startup_state() -> None:
    """Apply safe additive column checks and normalize legacy team status values."""
    with SessionLocal() as db:
        bind = db.get_bind()
        insp = inspect(bind)
        if insp.has_table("field_reports"):
            cols = {c["name"] for c in insp.get_columns("field_reports")}
            if "title" not in cols:
                db.execute(text("ALTER TABLE field_reports ADD COLUMN title VARCHAR(255)"))
        if insp.has_table("users"):
            user_cols = {c["name"] for c in insp.get_columns("users")}
            if "preferred_language" not in user_cols:
                db.execute(text("ALTER TABLE users ADD COLUMN preferred_language VARCHAR(16)"))
        if insp.has_table("citizen_reports"):
            cr_cols = {c["name"] for c in insp.get_columns("citizen_reports")}
            add_cr = {
                "region": "VARCHAR(128)",
                "location_label": "VARCHAR(255)",
                "observed_at": "DATETIME",
                "contact_info": "VARCHAR(128)",
                "attachment_name": "VARCHAR(255)",
                "attachment_data": "TEXT",
                "reviewed_at": "DATETIME",
                "updated_at": "DATETIME",
                "review_history": "JSON",
            }
            for col_name, col_type in add_cr.items():
                if col_name not in cr_cols:
                    db.execute(text(f"ALTER TABLE citizen_reports ADD COLUMN {col_name} {col_type}"))
        if insp.has_table("emergency_teams"):
            et_cols = {c["name"] for c in insp.get_columns("emergency_teams")}
            add_et = {
                "route_coords": "JSON",
                "route_distance_km": "FLOAT",
                "route_steps": "JSON",
                "route_source": "VARCHAR(32)",
            }
            for col_name, col_type in add_et.items():
                if col_name not in et_cols:
                    db.execute(text(f"ALTER TABLE emergency_teams ADD COLUMN {col_name} {col_type}"))
            db.execute(
                text(
                    "UPDATE emergency_teams SET status = CASE "
                    "WHEN assigned_incident_id IS NOT NULL THEN 'ON_SCENE' "
                    "ELSE 'AVAILABLE' END "
                    "WHERE status = 'CONTAINED'"
                )
            )
        db.commit()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    try:
        _ensure_safe_startup_state()
    except Exception:
        pass
    settings = get_settings()
    if settings.ML_AUTO_LOAD_ON_STARTUP:
        try:
            ml_registry.initialize(settings)
        except Exception:
            pass
    try:
        yield
    finally:
        ml_registry.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version="0.1.0",
        description=(
            "Orbital Earth-Watch (OEW): Space-to-ground wildfire hazard radar + "
            "SIMULATED UAV reconnaissance command platform. Operational spread projections "
            "and footprints are estimates unless explicitly marked boundary_status='verified'."
        ),
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    return app


app = create_app()
