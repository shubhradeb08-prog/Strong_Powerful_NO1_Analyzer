"""Generate conservative enhancement variants with full provenance.

The original image is never modified. Each variant records the operations,
their parameters, and quality before/after so providers and variants can be
compared on identical inputs later (Stage 10).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from ..domain.models import QualityMetrics, Transformation, Variant
from . import enhance
from .deskew import SkewEstimate, deskew
from .quality import BLUR_MILD, DARK_MEAN, LOW_CONTRAST, MIN_SHORT_SIDE_PX, NOISE_HIGH, UNEVEN_LIGHT, compute_quality

PERSPECTIVE_MIN_CONF = 0.6


@dataclass
class VariantImage:
    meta: Variant
    image: np.ndarray | None


@dataclass
class VariantPlan:
    purpose: str
    steps: list[tuple[str, dict, Callable[[np.ndarray], np.ndarray | None]]] = field(default_factory=list)


def plan_variants(img: np.ndarray, q: QualityMetrics, skew: SkewEstimate) -> list[VariantPlan]:
    base_steps: list = []
    corners, pconf = enhance.find_page_quad(img)
    if corners is not None and pconf >= PERSPECTIVE_MIN_CONF:
        base_steps.append(
            ("perspective_correct", {"confidence": round(pconf, 3)}, lambda im, c=corners: enhance.perspective_correct(im, c))
        )
    if skew.angle_deg is not None:
        base_steps.append(
            (
                "deskew",
                {"angle_deg": skew.angle_deg, "confidence": round(skew.confidence, 3)},
                lambda im, s=skew: deskew(im, s),
            )
        )
    short = min(q.width_px, q.height_px)
    if short < MIN_SHORT_SIDE_PX:
        f = round(min(3.0, MIN_SHORT_SIDE_PX / max(short, 1)), 2)
        base_steps.append(("upscale", {"factor": f, "interpolation": "cubic"}, lambda im, f=f: enhance.upscale(im, f)))

    plans = [VariantPlan("geometry_only_color", list(base_steps))]

    color = list(base_steps)
    if q.illumination_unevenness > UNEVEN_LIGHT:
        color.append(("normalize_illumination", {"kernel_frac": 0.05}, enhance.normalize_illumination))
    if q.noise_sigma > NOISE_HIGH:
        color.append(("denoise", {"strength": 7}, lambda im: enhance.denoise(im, 7)))
    if q.contrast_std < LOW_CONTRAST * 2 or q.brightness_mean < DARK_MEAN or q.blur_laplacian_var < BLUR_MILD:
        color.append(("clahe", {"clip_limit": 2.0, "tile": 8}, lambda im: enhance.clahe(im, 2.0, 8)))
    plans.append(VariantPlan("enhanced_color", color))

    shadow = list(base_steps) + [("remove_shadows", {}, enhance.remove_shadows)]
    plans.append(VariantPlan("shadow_removed", shadow))

    binar = list(base_steps) + [
        ("normalize_illumination", {"kernel_frac": 0.05}, enhance.normalize_illumination),
        ("binarize_adaptive_gaussian", {"block": 35, "c": 10}, lambda im: enhance.binarize_conservative(im, 35, 10)),
    ]
    plans.append(VariantPlan("binarized_conservative", binar))
    return plans


def run_plan(variant_id: str, page_index: int, img: np.ndarray, q_before: QualityMetrics, plan: VariantPlan) -> VariantImage:
    meta = Variant(
        id=variant_id,
        page_index=page_index,
        purpose=plan.purpose,
        original_size=(int(img.shape[1]), int(img.shape[0])),
        quality_before=q_before,
    )
    out = img.copy()
    try:
        for name, params, fn in plan.steps:
            res = fn(out)
            if res is None:  # step decided not to apply (e.g. negligible skew)
                meta.transformations.append(Transformation(name=name, params={**params, "skipped": True}))
                continue
            out = res
            meta.transformations.append(Transformation(name=name, params=params))
        meta.quality_after = compute_quality(out)
        meta.output_size = (int(out.shape[1]), int(out.shape[0]))
        meta.applied = True
        return VariantImage(meta, out)
    except Exception as e:  # never fail the page because one variant failed
        meta.applied = False
        meta.error = f"{type(e).__name__}"
        return VariantImage(meta, None)
