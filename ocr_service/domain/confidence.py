"""Confidence tiers and human-review ranking."""
from __future__ import annotations

from typing import Iterable, Optional

from .models import UNREADABLE, ConfidenceTier, Region, RegionType, UncertaintyKind

# Defaults; tuned per provider only after measured benchmarks (Stage 10).
HIGH_THRESHOLD = 0.90
MEDIUM_THRESHOLD = 0.70


def tier_for(confidence: Optional[float], high: float = HIGH_THRESHOLD, medium: float = MEDIUM_THRESHOLD) -> ConfidenceTier:
    if confidence is None:
        return ConfidenceTier.UNKNOWN
    if confidence >= high:
        return ConfidenceTier.HIGH
    if confidence >= medium:
        return ConfidenceTier.MEDIUM
    return ConfidenceTier.LOW


_TIER_WEIGHT = {
    ConfidenceTier.LOW: 0,
    ConfidenceTier.UNKNOWN: 1,
    ConfidenceTier.MEDIUM: 2,
    ConfidenceTier.HIGH: 3,
}

_UNCERTAINTY_WEIGHT = {
    UncertaintyKind.VISUALLY_UNREADABLE: 0,
    UncertaintyKind.PROVIDER_DISAGREEMENT: 1,
    UncertaintyKind.LOW_ENGINE_CONFIDENCE: 2,
    UncertaintyKind.SEMANTICALLY_UNUSUAL: 3,
    UncertaintyKind.NOT_RECOGNISED: 4,
    UncertaintyKind.NONE: 5,
}


def review_key(region: Region) -> tuple:
    """Sort key: most in need of human review first."""
    unverified_handwriting = region.type == RegionType.HANDWRITING and not region.handwriting_verified
    conf = region.confidence if region.confidence is not None else 0.5
    return (
        _TIER_WEIGHT[region.tier],
        0 if unverified_handwriting else 1,
        0 if region.type == RegionType.HANDWRITING else 1,
        _UNCERTAINTY_WEIGHT[region.uncertainty],
        conf,
        region.page_index,
        region.reading_order if region.reading_order is not None else 0,
    )


def rank_for_review(regions: Iterable[Region]) -> list[Region]:
    """Assign review_rank (1 = review first) and return regions in that order.

    Regions that come from a document's own text layer (PDF text, DOCX) with
    high confidence still get a rank, just a late one.
    """
    ordered = sorted(regions, key=review_key)
    for i, r in enumerate(ordered, start=1):
        r.review_rank = i
    return ordered


def mark_unreadable(region: Region, reason: str) -> Region:
    region.text = UNREADABLE
    region.tier = ConfidenceTier.LOW
    region.uncertainty = UncertaintyKind.VISUALLY_UNREADABLE
    region.warnings.append(reason)
    return region
