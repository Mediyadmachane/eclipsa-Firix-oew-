"""Cached ML model & LiveStore lifecycle manager (loaded once on startup, never per-request)."""

from __future__ import annotations

import threading
from pathlib import Path

from app.core.config import Settings, get_settings
from app.ml.live.model import FrozenModel
from app.ml.live.prototype import load_references
from app.ml.live.store import LiveStore


class MLModelRegistry:
    """Thread-safe singleton holding cached ONNX InferenceSession, references, and LiveStore."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.initialized: bool = False
        self.model: FrozenModel | None = None
        self.model_path: str | None = None
        self.model_error: str | None = None
        self.references: list = []
        self.reference_version: str | None = None
        self.live_store: LiveStore | None = None
        self.live_state_path: Path | None = None

    def resolve_live_state_path(self, cfg: Settings | None = None) -> Path:
        settings = cfg or get_settings()
        if settings.ML_LIVE_STATE_PATH.strip():
            return Path(settings.ML_LIVE_STATE_PATH.strip())
        return Path(settings.ML_REPORT_DIR) / "live" / "state.sqlite"

    def initialize(self, cfg: Settings | None = None, *, force: bool = False) -> None:
        settings = cfg or get_settings()
        with self._lock:
            if self.initialized and not force:
                return
            self._close_store_locked()
            self.model = None
            self.model_error = None
            self.model_path = settings.ML_ONNX_MODEL_PATH.strip() or None

            if self.model_path:
                candidate = Path(self.model_path)
                if candidate.is_file():
                    try:
                        self.model = FrozenModel(candidate)
                    except Exception as exc:
                        self.model_error = str(exc)
                else:
                    self.model_error = f"Configured ONNX artifact not found: {candidate}"

            self.references = []
            self.reference_version = None
            hist_str = settings.ML_HISTORY_ROOT.strip()
            if hist_str:
                hist_root = Path(hist_str)
                if (hist_root / "raw").is_dir():
                    try:
                        self.references, self.reference_version = load_references(hist_root)
                    except Exception:
                        pass

            self.live_state_path = self.resolve_live_state_path(settings)
            self.initialized = True

    def load_model(self, path: Path, *, allow_probe: bool = False) -> FrozenModel:
        with self._lock:
            loaded = FrozenModel(path, allow_probe=allow_probe)
            self._close_store_locked()
            self.model = loaded
            self.model_path = str(path)
            self.model_error = None
            self.initialized = True
            return loaded

    def ensure_initialized(self) -> None:
        if not self.initialized:
            self.initialize()

    def get_model(self) -> FrozenModel | None:
        self.ensure_initialized()
        return self.model

    def get_live_store(self, state_path: Path | None = None) -> LiveStore:
        with self._lock:
            self.ensure_initialized()
            target = state_path or self.live_state_path or self.resolve_live_state_path()
            if self.live_store is not None and self.live_state_path == target:
                return self.live_store
            self._close_store_locked()
            self.live_state_path = target
            self.live_store = LiveStore(
                target,
                model=self.model,
                references=self.references,
                reference_version=self.reference_version,
            )
            return self.live_store

    def status(self) -> dict:
        with self._lock:
            self.ensure_initialized()
            state_path = self.live_state_path or self.resolve_live_state_path()
            alert_count = 0
            if self.live_store is not None:
                try:
                    alert_count = self.live_store.db.execute(
                        "SELECT count(*) FROM alerts"
                    ).fetchone()[0]
                except Exception:
                    alert_count = 0
            return {
                "initialized": self.initialized,
                "model_loaded": self.model is not None,
                "model_path": self.model_path,
                "model_version": self.model.version if self.model else None,
                "model_classes": list(self.model.classes) if self.model else [],
                "model_stages": sorted(self.model.stages) if self.model else [],
                "model_error": self.model_error,
                "reference_count": len(self.references),
                "reference_version": self.reference_version,
                "live_state_path": str(state_path),
                "live_alerts_count": int(alert_count),
            }

    def _close_store_locked(self) -> None:
        if self.live_store is not None:
            try:
                self.live_store.db.close()
            except Exception:
                pass
            self.live_store = None

    def shutdown(self) -> None:
        with self._lock:
            self._close_store_locked()
            self.model = None
            self.initialized = False


ml_registry = MLModelRegistry()
