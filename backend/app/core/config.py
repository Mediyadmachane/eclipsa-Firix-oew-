import secrets
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration for Orbital Earth-Watch (OEW).

    All operational thresholds, model coefficients, and environment settings
    live here with documented defaults.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application & API
    PROJECT_NAME: str = "Orbital Earth-Watch (OEW)"
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
            "http://localhost:3002",
            "http://127.0.0.1:3002",
        ]
    )

    # Database
    DATABASE_URL: str = "postgresql+psycopg://oew:oew_dev_password@db:5432/oew"

    # Data Sources
    DATASET_ZIP_PATH: str = "data/raw/track2_earthwatch.zip"
    ENABLE_LIVE_ADAPTERS: bool = False
    FIRMS_MAP_KEY: str = ""

    # Phase 1: Confidence mapping thresholds (never invent numbers for text levels)
    CONFIDENCE_LOW_MAX_PCT: float = 30.0  # < 30 -> "low"
    CONFIDENCE_NOMINAL_MAX_PCT: float = 80.0  # 30..79.99 -> "nominal", >= 80 -> "high"

    # Phase 2: Fire Detection & Classification
    STATIONARY_RADIUS_KM: float = 1.0
    STATIONARY_MIN_DETECTIONS: int = 50
    STATIONARY_MIN_DISTINCT_DAYS: int = 3
    STATIONARY_MIN_DISTINCT_PASSES: int = 6
    STATIONARY_PASS_BUCKET_HOURS: int = 4  # Satellite overpass grouping window
    STATIONARY_MAX_FRP_CV: float = 0.25

    NOISE_NEIGHBOR_RADIUS_KM: float = 2.0
    NOISE_NEIGHBOR_TIME_HOURS: float = 12.0
    NOISE_MIN_NEIGHBORS: int = 1  # Isolated if fewer neighbors than this AND low/null confidence

    DBSCAN_EPS_KM: float = 1.5
    DBSCAN_MIN_SAMPLES: int = 5
    ROLLING_WINDOW_HOURS: int = 6
    ROLLING_STEP_HOURS: int = 6
    PIXEL_HALF_WIDTH_KM: float = 0.375  # 375m VIIRS / half of 750m pixel footprint buffer
    INCIDENT_LINK_CENTROID_KM: float = 5.0
    EONET_MATCH_MAX_DIST_KM: float = 25.0
    EONET_MATCH_TIME_HOURS: float = 48.0

    # Severity scoring thresholds (area_km2, total_frp_mw)
    SEVERITY_CRITICAL_FRP_MW: float = 1000.0
    SEVERITY_CRITICAL_AREA_KM2: float = 25.0
    SEVERITY_HIGH_FRP_MW: float = 300.0
    SEVERITY_HIGH_AREA_KM2: float = 10.0
    SEVERITY_MEDIUM_FRP_MW: float = 75.0
    SEVERITY_MEDIUM_AREA_KM2: float = 2.5

    # Phase 3: Wind-Coupled Spread (simplified operational projection)
    # Meteorological "from": wind_bearing_deg is direction wind blows FROM (downwind = +180 deg)
    # Vector "to": wind_bearing_deg is direction wind blows TOWARD (downwind = +0 deg)
    WIND_BEARING_CONVENTION: Literal["from", "to"] = "from"
    SPREAD_R0_KMH: float = 0.5
    SPREAD_WIND_COEFF: float = 0.08
    SPREAD_SLOPE_COEFF: float = 0.03
    SPREAD_FUEL_BASE: float = 0.5
    SPREAD_LB_WIND_COEFF: float = 0.1
    SPREAD_HORIZONS_HOURS: list[float] = Field(default_factory=lambda: [1.0, 3.0, 6.0])
    SPREAD_MAX_INTERP_HOURS: float = 6.0

    # Phase 4: Smart Alerts & Deduplication
    ALERT_COOLDOWN_MINUTES: int = 30
    ALERT_ESCALATION_AREA_PCT: float = 25.0
    ALERT_ESCALATION_FRP_PCT: float = 30.0
    ALERT_ETI_WARNING_HOURS: float = 3.0
    ALERT_ETI_CRITICAL_HOURS: float = 1.0

    # Phase 5: UAV Operations (SIMULATED only)
    UAV_SWATH_OVERLAP_RATIO: float = 0.15
    UAV_DEFAULT_BATTERY_CONSUMPTION_PER_MIN_PCT: float = 1.818  # ~100% / 55 min
    UAV_SIM_TICK_SECONDS: float = 2.0
    UAV_SIM_TIME_MULTIPLIER: float = 60.0  # 1 real sec = 60 sim sec by default for demos

    # Phase 10: Authentication & Role-Based Access Control
    JWT_SECRET_KEY: str = Field(default_factory=lambda: secrets.token_urlsafe(32))
    JWT_EXPIRE_MINUTES: int = 720

    # ML Integration: Model Lifecycle, Live Store & Historical Pilot
    ML_REPORT_DIR: str = "data/ml_reports"
    ML_ONNX_MODEL_PATH: str = ""
    ML_LIVE_STATE_PATH: str = ""
    ML_HISTORY_ROOT: str = ""
    ML_AUTO_LOAD_ON_STARTUP: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
