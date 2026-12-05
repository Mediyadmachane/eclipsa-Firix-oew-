"""Incident identities and verified classes enter only through an independent review."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, get_args
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

type IncidentClass = Literal["wildfire", "agricultural_burn", "industrial_heat", "other_non_fire"]
CLASSES = get_args(IncidentClass.__value__)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    run_id: UUID
    cluster_id: UUID
    incident_id: str = Field(min_length=1)
    group_id: str = Field(min_length=1)
    label: IncidentClass
    quality: Literal["verified"]
    evidence_ref: str = Field(min_length=1)
    reviewer: str = Field(min_length=1)
    reviewed_at: AwareDatetime


def load_reviews(path: Path | None, run_id, cluster_ids) -> dict[str, Review]:
    if path is None:
        return {}
    reviews, incidents = {}, {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if sorted(reader.fieldnames or []) != sorted(Review.model_fields):
            raise ValueError("Review CSV must use the documented header")
        for record in reader:
            review = Review.model_validate(record)
            cid = str(review.cluster_id)
            if review.run_id != run_id or review.cluster_id not in cluster_ids:
                raise ValueError("Review belongs to another clustering snapshot")
            if cid in reviews:
                raise ValueError("Duplicate or ambiguous cluster review")
            identity = review.label, review.group_id
            if incidents.setdefault(review.incident_id, identity) != identity:
                raise ValueError("Conflicting class or split group for one incident")
            reviews[cid] = review
    return reviews


def class_support(reviews) -> dict[str, dict[str, int]]:
    reviews = list(reviews)
    return {
        label: dict(
            verified_clusters=sum(r.label == label for r in reviews),
            independent_incidents=len({r.incident_id for r in reviews if r.label == label}),
            independent_groups=len({r.group_id for r in reviews if r.label == label}),
        )
        for label in CLASSES
    }


def holdout_inventory(reviews, intervals, cutoff: datetime) -> dict:
    """Audit class support across a proposed cutoff without releasing a training split."""
    if cutoff.utcoffset() is None:
        raise ValueError("The holdout boundary must include a timezone")
    groups = defaultdict(list)
    for cid, review in reviews.items():
        groups[review.group_id].append((review, *intervals[cid]))
    partitions = {"before": [], "later": [], "crosses_cutoff": []}
    for group in groups.values():
        if max(end for _, _, end in group) < cutoff:
            partition = "before"
        elif min(start for _, start, _ in group) >= cutoff:
            partition = "later"
        else:
            partition = "crosses_cutoff"
        partitions[partition].extend(r for r, _, _ in group)
    return dict(
        cutoff=cutoff.astimezone(UTC).isoformat(),
        **{name: class_support(items) for name, items in partitions.items()},
    )
