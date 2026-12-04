"""Replay real mentor observations into temporary live state; no fitted estimator needed."""

import argparse
import csv
import json
import math
import platform
from datetime import timedelta
from itertools import batched
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from app.core.config import settings
from app.ml.features import SCHEMA_VERSION, EnvironmentFeatures, Thermal
from app.ml.history.acquire import sha
from app.ml.history.dataset import CLASSES
from app.ml.history.records import member

from .model import FrozenModel
from .prototype import load_references
from .store import LiveStore


def probe(path):
    """Create a fixed 100-tree, depth-four traversal workload with arbitrary leaf outputs."""
    import onnx
    from onnx import TensorProto, helper

    fields = sorted(
        Thermal.model_fields.keys() | EnvironmentFeatures.model_fields.keys()
    )
    attrs = {
        k: []
        for k in (
            "nodes_treeids",
            "nodes_nodeids",
            "nodes_featureids",
            "nodes_modes",
            "nodes_values",
            "nodes_truenodeids",
            "nodes_falsenodeids",
            "target_treeids",
            "target_nodeids",
            "target_ids",
            "target_weights",
        )
    }
    for t in range(100):
        for n in range(31):
            leaf = n >= 15
            for key, value in zip(
                (
                    "treeids",
                    "nodeids",
                    "featureids",
                    "modes",
                    "values",
                    "truenodeids",
                    "falsenodeids",
                ),
                (
                    t,
                    n,
                    (t + n) % len(fields),
                    "LEAF" if leaf else "BRANCH_LEQ",
                    1.0,
                    0 if leaf else 2 * n + 1,
                    0 if leaf else 2 * n + 2,
                ),
                strict=True,
            ):
                attrs["nodes_" + key].append(value)
            if leaf:
                for key, value in zip(
                    ("treeids", "nodeids", "ids", "weights"),
                    (t, n, (t + n) % len(CLASSES), 0.01),
                    strict=True,
                ):
                    attrs["target_" + key].append(value)
    node = helper.make_node(
        "TreeEnsembleRegressor",
        ["X"],
        ["probabilities"],
        domain="ai.onnx.ml",
        n_targets=len(CLASSES),
        **attrs,
    )
    graph = helper.make_graph(
        [node],
        "timing_probe",
        [helper.make_tensor_value_info("X", TensorProto.FLOAT, [None, len(fields)])],
        [
            helper.make_tensor_value_info(
                "probabilities", TensorProto.FLOAT, [None, len(CLASSES)]
            )
        ],
    )
    model = helper.make_model(
        graph,
        ir_version=9,
        opset_imports=[
            helper.make_opsetid("", 17),
            helper.make_opsetid("ai.onnx.ml", 3),
        ],
    )
    helper.set_model_props(
        model,
        dict(
            feature_schema_version=SCHEMA_VERSION,
            feature_order=json.dumps(fields),
            classes=json.dumps(CLASSES),
            stages='["provisional","closed"]',
            probability_output="probabilities",
            purpose="benchmark-only",
        ),
    )
    onnx.save(model, path)


def summary(values):
    ordered = sorted(values)
    return dict(
        n=len(values),
        median_ms=median(values) if values else None,
        p95_ms=ordered[math.ceil(len(values) * 0.95) - 1] if values else None,
    )


def run(path, batch_size, mode, model_path=None, history_root=None):
    with path.open(encoding="utf-8-sig", newline="") as f:
        valid = []
        rejected = 0
        for r in csv.DictReader(f):
            try:
                p = member(r)
            except ValueError:
                rejected += 1
                continue
            valid.append((p.utc, p.detection_id, r))
    valid.sort(key=lambda item: item[:2])
    if not valid or batch_size < 1:
        raise ValueError("Benchmark needs observations and a positive batch size")
    feature, inference, prototype, end = [], [], [], []
    duplicates = late = 0
    with TemporaryDirectory() as tmp:
        if mode == "probe":
            model_path = Path(tmp) / "timing-only.onnx"
            probe(model_path)
        model = (
            FrozenModel(model_path, allow_probe=mode == "probe") if model_path else None
        )
        refs, version = load_references(history_root) if history_root else ((), None)
        state = LiveStore(
            Path(tmp) / "state.sqlite",
            model=model,
            references=refs,
            reference_version=version,
        )
        try:
            for batch in batched(valid, batch_size):
                start = perf_counter()
                timing = state.apply([member(r) for _, _, r in batch])
                end.append((perf_counter() - start) * 1000)
                feature.extend(timing["feature_ms"])
                inference.extend(timing["inference_ms"])
                prototype.extend(timing["prototype_ms"])
                duplicates += timing["duplicates"]
                late += timing["late"]
            # Flush for a complete replay; exclude this artificial idle tick from timings.
            state.apply([], advance_to=valid[-1][0] + timedelta(hours=2))
            events = state.db.execute("SELECT count(*) FROM alerts").fetchone()[0]
        finally:
            state.db.close()
    return dict(
        mode=mode,
        model_sha256=model.version if model else None,
        input_sha256=sha(path.read_bytes()),
        observations=len(valid) - duplicates,
        duplicate_rows=duplicates,
        invalid_rows=rejected,
        late_rows=late,
        batch_size=batch_size,
        alert_revisions_including_flush=events,
        python=platform.python_version(),
        platform=platform.platform(),
        feature_extraction_per_cluster=summary(feature),
        model_inference_per_cluster=summary(inference),
        prototype_per_cluster=summary(prototype),
        reference_snapshot=version,
        end_to_end_per_batch=summary(end),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        type=Path,
        default=settings().data_dir / "firms_thermal_detections_15000.csv",
    )
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--history-root", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--probe", action="store_true")
    group.add_argument("--model", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            run(
                args.input,
                args.batch_size,
                "probe" if args.probe else "artifact" if args.model else "none",
                args.model,
                args.history_root,
            ),
            indent=2,
        )
    )
