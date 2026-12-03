"""Images prepared for text recognition, and merging of several reading passes.

Measured on the synthetic benchmark (docs/benchmark-results.md): grey, upscaled,
gently denoised and lightly sharpened pages read best with EasyOCR. Contrast
stretching and binarisation made results worse, so they are not used here
(the user can still apply them in the Adjust panel). Pages that still read
poorly get a second pass with stronger noise removal, and each line keeps the
reading the engine was most confident about.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from ..domain.models import BBox, ConfidenceTier, Region, TextCandidate

MIN_SHORT_SIDE = 800  # measured: 700-800 read best; 1000+ split small Bengali words
MAX_UPSCALE = 3.5
MAX_PIXELS = 30_000_000
WEAK_SHARE = 0.3  # share of low-confidence lines that triggers a second pass
LOW_CONF = 0.55


@dataclass
class OcrPass:
    name: str
    denoise: float
    sharpen: float
    steps: list[str]


PRIMARY = OcrPass("enhanced", denoise=6, sharpen=0.4, steps=["upscaled", "noise removed", "sharpened"])
STRONG = OcrPass("enhanced_strong", denoise=9, sharpen=0.0, steps=["upscaled", "strong noise removal"])


def upscale_factor(shape: tuple[int, ...]) -> float:
    h, w = shape[:2]
    f = max(1.0, min(MAX_UPSCALE, MIN_SHORT_SIDE / max(1, min(h, w))))
    if h * w * f * f > MAX_PIXELS:
        f = max(1.0, (MAX_PIXELS / (h * w)) ** 0.5)
    return f


def prepare(img: np.ndarray, p: OcrPass) -> np.ndarray:
    """Grey, upscaled (uniformly, so coordinates are unchanged), denoised, sharpened."""
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    f = upscale_factor(g.shape)
    if f > 1.01:
        g = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
    if p.denoise > 0:
        g = cv2.fastNlMeansDenoising(g, None, h=float(p.denoise), templateWindowSize=7, searchWindowSize=21)
    if p.sharpen > 0:
        blur = cv2.GaussianBlur(g, (0, 0), 1.5)
        g = cv2.addWeighted(g, 1 + p.sharpen, blur, -p.sharpen, 0)
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)


def is_weak(regions: list[Region]) -> bool:
    texts = [r for r in regions if r.text]
    if not texts:
        return True
    low = sum(1 for r in texts if (r.confidence or 0.0) < LOW_CONF)
    return low / len(texts) >= WEAK_SHARE


def _iou(a: BBox, b: BBox) -> float:
    ix = max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))
    iy = max(0.0, min(a.y1, b.y1) - max(a.y0, b.y0))
    inter = ix * iy
    union = a.width * a.height + b.width * b.height - inter
    return inter / union if union > 0 else 0.0


def _cover(a: BBox, b: BBox) -> float:
    """Share of the smaller box that lies inside the other one."""
    ix = max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))
    iy = max(0.0, min(a.y1, b.y1) - max(a.y0, b.y0))
    small = min(a.width * a.height, b.width * b.height)
    return ix * iy / small if small > 0 else 0.0


def merge_passes(primary: list[Region], other: list[Region], min_new_conf: float = 0.3) -> list[Region]:
    """Per line keep the more confident reading; the other reading becomes a candidate.
    Lines only the second pass found are added when reasonably confident."""
    out = list(primary)
    for r in other:
        if r.bbox is None or not r.text:
            continue
        best_i, best_iou = -1, 0.4
        for i, c in enumerate(out):
            if c.bbox is not None:
                v = _iou(c.bbox, r.bbox)
                if v > best_iou:
                    best_i, best_iou = i, v
        if best_i < 0:
            # a piece of a line that is already there (different box split) would repeat its text
            inside = any(c.bbox is not None and _cover(c.bbox, r.bbox) >= 0.6 for c in out)
            if not inside and (r.confidence or 0.0) >= min_new_conf:
                out.append(r)
            continue
        cur = out[best_i]
        winner, loser = (r, cur) if (r.confidence or 0.0) > (cur.confidence or 0.0) else (cur, r)
        if loser.text and loser.text != winner.text and all(c.text != loser.text for c in winner.candidates):
            winner.candidates.append(TextCandidate(text=loser.text, confidence=loser.confidence,
                                                   provider_id=loser.provider_id, variant_id=loser.variant_id))
        if winner is r:
            r.id = cur.id
            r.candidates.extend(c for c in cur.candidates if c.text != r.text and c not in r.candidates)
            out[best_i] = r
    return out


def tier_counts(regions: list[Region]) -> dict[str, int]:
    out = {t.value: 0 for t in ConfidenceTier}
    for r in regions:
        out[r.tier.value] += 1
    return out
