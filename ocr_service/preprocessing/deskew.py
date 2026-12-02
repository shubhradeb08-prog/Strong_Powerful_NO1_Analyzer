"""Skew estimation and correction."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .quality import ink_mask, to_gray


@dataclass
class SkewEstimate:
    angle_deg: float | None  # positive = content rotated counter-clockwise
    confidence: float  # 0..1 sharpness of the projection peak


def estimate_skew(img: np.ndarray, max_angle: float = 15.0, step: float = 0.25) -> SkewEstimate:
    """Projection-profile skew estimate on the ink mask.

    Rotating the ink by -angle should produce the sharpest horizontal
    row profile (text lines aligned). Returns None when there is too little
    ink to judge.
    """
    gray = to_gray(img)
    h, w = gray.shape
    scale = 1000 / max(h, w) if max(h, w) > 1000 else 1.0
    if scale != 1.0:
        gray = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ink = ink_mask(gray)
    if (ink > 0).mean() < 0.002:
        return SkewEstimate(None, 0.0)
    ch, cw = ink.shape
    center = (cw / 2, ch / 2)
    best_angle, best_score, scores = 0.0, -1.0, []

    def score_at(a: float) -> float:
        m = cv2.getRotationMatrix2D(center, a, 1.0)
        rot = cv2.warpAffine(ink, m, (cw, ch), flags=cv2.INTER_NEAREST, borderValue=0)
        prof = rot.sum(axis=1).astype(np.float64)
        return float(np.var(prof))

    # coarse then fine search
    coarse = np.arange(-max_angle, max_angle + 1e-9, 1.0)
    for a in coarse:
        s = score_at(float(a))
        scores.append(s)
        if s > best_score:
            best_angle, best_score = float(a), s
    for a in np.arange(best_angle - 1.0, best_angle + 1.0 + 1e-9, step):
        s = score_at(float(a))
        if s > best_score:
            best_angle, best_score = float(a), s
    arr = np.array(scores)
    conf = float(np.clip((best_score - np.median(arr)) / (best_score + 1e-9), 0.0, 1.0))
    # Rotating by +best_angle (CCW) straightens the page, so content is skewed by -best_angle.
    return SkewEstimate(angle_deg=round(-best_angle, 2), confidence=conf)


def rotate(img: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate counter-clockwise by angle_deg, expanding the canvas, white fill."""
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle_deg, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    border = (255, 255, 255) if img.ndim == 3 else 255
    return cv2.warpAffine(img, m, (nw, nh), flags=cv2.INTER_CUBIC, borderValue=border)


def deskew(img: np.ndarray, est: SkewEstimate, min_angle: float = 0.3, min_conf: float = 0.2) -> np.ndarray | None:
    """Return a deskewed copy, or None when correction is not warranted."""
    if est.angle_deg is None or abs(est.angle_deg) < min_angle or est.confidence < min_conf:
        return None
    return rotate(img, -est.angle_deg)
