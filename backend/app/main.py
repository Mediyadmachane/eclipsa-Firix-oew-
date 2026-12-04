from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from app.api.v1 import api_router
from app.core.config import get_settings
from app.db.session import SessionLocal


def _ensure_safe_startup_state() -> None:
    """Apply safe additive column checks and normalize legacy team status values."""
    with SessionLocal() as db:
        bind = db.get_bind()
        insp = inspect(bind)
        if insp.has_table("field_reports"):
            cols = {c["name"] for c in insp.get_columns("field_reports")}
            if "title" not in cols:
                db.execute(text("ALTER TABLE field_reports ADD COLUMN title VARCHAR(255)"))
        if insp.has_table("emergency_teams"):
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
    yield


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
