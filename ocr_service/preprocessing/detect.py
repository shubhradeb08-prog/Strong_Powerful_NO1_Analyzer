"""Local page-problem detection and text-block layout (no recognition).

Local layout finds *where* content is. It does not decide printed vs
handwritten: that is left UNKNOWN until a handwriting-capable provider
classifies it (spec: separate detection from recognition, never guess).
"""
from __future__ import annotations

import cv2
import numpy as np

from ..domain.models import (
    BBox,
    ConfidenceTier,
    Issue,
    QualityMetrics,
    Region,
    RegionSource,
    RegionType,
    Severity,
    UncertaintyKind,
)
from . import quality as Q
from .deskew import SkewEstimate
from .quality import ink_mask, to_gray


def page_issues(page_index: int, q: QualityMetrics, skew: SkewEstimate | None, rotation_deg: int) -> list[Issue]:
    out: list[Issue] = []

    def add(code: str, sev: Severity, msg: str, **details) -> None:
        out.append(Issue(code=code, severity=sev, message=msg, page_index=page_index, details=details))

    if q.ink_fraction < Q.BLANK_INK:
        add("blank_page", Severity.INFO, "Page is blank or nearly blank.", ink_fraction=round(q.ink_fraction, 5))
    if q.blur_laplacian_var < Q.BLUR_SEVERE:
        add("severe_blur", Severity.WARNING, "Severe blur detected.", laplacian_var=round(q.blur_laplacian_var, 1))
    elif q.blur_laplacian_var < Q.BLUR_MILD:
        add("mild_blur", Severity.INFO, "Some blur detected.", laplacian_var=round(q.blur_laplacian_var, 1))
    dpi = q.estimated_dpi
    if (dpi is not None and dpi < Q.LOW_DPI) or min(q.width_px, q.height_px) < Q.MIN_SHORT_SIDE_PX:
        add("low_resolution", Severity.WARNING, "Low resolution; small text may be unreadable.",
            dpi=dpi, short_side_px=min(q.width_px, q.height_px))
    if q.brightness_mean < Q.DARK_MEAN or q.dark_fraction > 0.5:
        add("underexposed", Severity.WARNING, "Image is too dark.", brightness=round(q.brightness_mean, 1))
    if q.brightness_mean > Q.BRIGHT_MEAN and q.contrast_std < Q.LOW_CONTRAST:
        add("overexposed_or_faded", Severity.WARNING, "Image is washed out or faded.",
            brightness=round(q.brightness_mean, 1), contrast=round(q.contrast_std, 1))
    elif q.contrast_std < Q.LOW_CONTRAST and q.ink_fraction >= Q.BLANK_INK:
        add("low_contrast", Severity.WARNING, "Low contrast.", contrast=round(q.contrast_std, 1))
    if q.noise_sigma > Q.NOISE_HIGH:
        add("noisy", Severity.INFO, "Image is noisy.", noise_sigma=round(q.noise_sigma, 2))
    if q.illumination_unevenness > Q.UNEVEN_LIGHT:
        add("uneven_lighting_or_shadow", Severity.WARNING, "Uneven lighting or shadows.",
            unevenness=round(q.illumination_unevenness, 3))
    if q.edge_ink_fraction > Q.EDGE_INK:
        add("cropped_edges", Severity.WARNING, "Content touches the page edge; parts may be cut off.",
            edge_ink_fraction=round(q.edge_ink_fraction, 3))
    if q.blockiness > Q.BLOCKINESS_HIGH:
        add("compression_artifacts", Severity.INFO, "JPEG compression artifacts detected.",
            blockiness=round(q.blockiness, 2))
    if rotation_deg:
        add("rotated_page", Severity.INFO, f"Page was rotated {rotation_deg} degrees by its metadata.",
            rotation_deg=rotation_deg)
    if skew is not None and skew.angle_deg is not None and abs(skew.angle_deg) >= 0.5:
        add("skewed", Severity.INFO, f"Page is skewed by about {skew.angle_deg} degrees.",
            angle_deg=skew.angle_deg, confidence=round(skew.confidence, 3))
    return out


def detect_blocks(img: np.ndarray, page_index: int, id_prefix: str, min_area_frac: float = 0.0004) -> list[Region]:
    """Find text/content blocks by morphological grouping of ink."""
    gray = to_gray(img)
    h, w = gray.shape
    scale = 1600 / max(h, w) if max(h, w) > 1600 else 1.0
    g = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA) if scale != 1.0 else gray
    ink = ink_mask(g)
    gh, gw = ink.shape
    # connect characters into lines, lines into blocks
    kx = max(9, gw // 60)
    ky = max(5, gh // 120)
    joined = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (kx, ky)))
    joined = cv2.dilate(joined, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    regions: list[Region] = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if bw * bh < min_area_frac * gw * gh:
            continue
        if bw > 0.98 * gw and bh > 0.98 * gh:  # whole-page frame, not a block
            continue
        bbox = BBox.from_pixels(x, y, x + bw, y + bh, gw, gh)
        regions.append(
            Region(
                id=f"{id_prefix}-r{len(regions):04d}",
                page_index=page_index,
                type=RegionType.UNKNOWN,
                type_confidence=ConfidenceTier.UNKNOWN,
                bbox=bbox,
                text=None,
                tier=ConfidenceTier.UNKNOWN,
                uncertainty=UncertaintyKind.NOT_RECOGNISED,
                source=RegionSource.LOCAL_LAYOUT,
                provider_id=None,
                warnings=["Layout only: no text recognition has run on this region."],
            )
        )
    return regions
