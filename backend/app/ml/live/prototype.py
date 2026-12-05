"""Explain observation support and weak reference associations for the MVP."""

from __future__ import annotations

from pathlib import Path

from app.ml.history.acquire import ASSETS, canonical, sha, snapshot
from app.ml.history.records import match, vector_refs

VERSION = "observation-support-v1"


def load_references(root: Path):
    refs, hashes = {}, {}
    for key, asset in ASSETS.items():
        if asset["source"] not in ("fpa", "effis", "atlas") or not (root / "raw" / key).exists():
            continue
        folder, receipt = snapshot(root, asset)
        hashes[key] = receipt["sha256"]
        regions = ("DZ", "US") if asset["country"] == "both" else (asset["country"],)
        for country in regions:
            for ref in vector_refs(
                dict(asset, region=country), folder / asset["file"], receipt["delivery"]
            ):
                identity = (ref.source, ref.id)
                prior = refs.get(identity)
                if prior is not None and prior != ref:
                    raise ValueError("Conflicting incident reference")
                refs[identity] = ref
    return list(refs.values()), sha(canonical(hashes).encode())


def describe(features: dict, stage: str, references=()) -> dict:
    components = dict(
        detections=40 * min(features["detection_count"] / 25, 1),
        observation_times=30 * min(features["unique_observation_times"] / 4, 1),
        observed_duration=30 * min(features["duration_hours"], 1),
    )
    return dict(
        mode="prototype",
        reference_status="reference match" if references else "no verified match",
        reference_matches=list(references),
        reference_confidence="weak" if references else "unknown",
        verified_label=None,
        candidate_status=stage,
        score=round(sum(components.values()), 2),
        score_kind="rule-based observation support (0–100)",
        score_version=VERSION,
        score_components=components,
        explanation=(
            "Observation support adds up to 40 points for 25 detections, "
            "30 for four distinct acquisition times, and 30 for an observed span of one hour. "
            "Each contribution is capped. This prototype score is not a validated ML probability."
        ),
        uncertainty=[
            "A candidate and a reference association require incident-level review.",
            "Unmatched observations have unknown cause.",
            "Satellite sampling is intermittent and observations can share the same incident.",
            "Historical references describe recorded events and may have become available after observation.",
            "Spatial extent describes observed detections. Future spread and damage are unknown.",
        ],
    )


def reference_matches(members, references):
    return match(members, references)
