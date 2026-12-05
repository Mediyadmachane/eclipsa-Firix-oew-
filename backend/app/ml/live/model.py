"""Optional frozen ONNX inference. The artifact supplies its ordered feature contract."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.ml.features import SCHEMA_VERSION, EnvironmentFeatures, Thermal
from app.ml.history.dataset import CLASSES


class FrozenModel:
    def __init__(self, path: Path, *, allow_probe: bool = False):
        import onnxruntime as ort

        payload = Path(path).read_bytes()
        self.version = hashlib.sha256(payload).hexdigest()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            payload, sess_options=opts, providers=["CPUExecutionProvider"]
        )
        meta = self.session.get_modelmeta().custom_metadata_map
        if meta.get("purpose") == "benchmark-only" and not allow_probe:
            raise ValueError("Timing probes cannot publish operational predictions")
        self.fields = json.loads(meta["feature_order"])
        self.classes = json.loads(meta["classes"])
        self.stages = set(json.loads(meta["stages"]))
        if meta["feature_schema_version"] != SCHEMA_VERSION or sorted(self.fields) != sorted(
            Thermal.model_fields.keys() | EnvironmentFeatures.model_fields.keys()
        ):
            raise ValueError("Model feature schema mismatch")
        if (
            len(self.classes) < 2
            or len(set(self.classes)) != len(self.classes)
            or not set(self.classes) <= set(CLASSES)
        ):
            raise ValueError("Invalid model label vocabulary")
        if not self.stages or not self.stages <= {"provisional", "closed"}:
            raise ValueError("Invalid inference stages")
        (self.input,) = self.session.get_inputs()
        self.output = meta["probability_output"]
        if self.input.type != "tensor(float)" or self.input.shape[-1] != len(self.fields):
            raise ValueError("Expected a float32 cluster feature tensor")

    def predict(self, row: dict) -> dict[str, float]:
        import numpy as np

        tensor = np.asarray(
            [[np.nan if row.get(k) is None else float(row[k]) for k in self.fields]],
            dtype=np.float32,
        )
        scores = self.session.run([self.output], {self.input.name: tensor})[0]
        if (
            scores.shape != (1, len(self.classes))
            or not np.isfinite(scores).all()
            or (scores < 0).any()
            or (scores > 1).any()
            or not np.isclose(scores.sum(), 1, atol=1e-5)
        ):
            raise ValueError("Invalid model probability output")
        return dict(zip(self.classes, map(float, scores[0]), strict=True))
