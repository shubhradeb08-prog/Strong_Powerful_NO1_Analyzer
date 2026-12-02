"""Page quality metrics computed locally with OpenCV."""
from __future__ import annotations

import cv2
import numpy as np

from ..domain.models import QualityMetrics

# Thresholds are starting points, documented so they can be tuned with
# measured samples in Stage 10. They are not accuracy claims.
BLUR_SEVERE = 40.0
BLUR_MILD = 120.0
LOW_DPI = 150.0
MIN_SHORT_SIDE_PX = 800
DARK_MEAN = 70.0
BRIGHT_MEAN = 225.0
LOW_CONTRAST = 25.0
NOISE_HIGH = 12.0
UNEVEN_LIGHT = 0.25
BLANK_INK = 0.002
EDGE_INK = 0.15
BLOCKINESS_HIGH = 1.35


def to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def _work(gray: np.ndarray, max_side: int = 2000) -> np.ndarray:
    h, w = gray.shape[:2]
    s = max(h, w)
    if s <= max_side:
        return gray
    f = max_side / s
    return cv2.resize(gray, (int(w * f), int(h * f)), interpolation=cv2.INTER_AREA)


def ink_mask(gray: np.ndarray) -> np.ndarray:
    """Dark-on-light 'ink' mask with an adaptive threshold."""
    g = cv2.GaussianBlur(gray, (3, 3), 0)
    m = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    return m


def noise_sigma(gray: np.ndarray) -> float:
    """Immerkaer fast noise variance estimate."""
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float64)
    h, w = gray.shape
    if h < 3 or w < 3:
        return 0.0
    conv = cv2.filter2D(gray.astype(np.float64), -1, k)
    sigma = np.sum(np.abs(conv[1:-1, 1:-1])) * np.sqrt(0.5 * np.pi) / (6.0 * (w - 2) * (h - 2))
    return float(sigma)


def blockiness(gray: np.ndarray) -> float:
    """Ratio of luminance jumps on 8px grid boundaries vs elsewhere (~1 = none)."""
    g = gray.astype(np.float32)
    if g.shape[1] < 32:
        return 1.0
    d = np.abs(np.diff(g, axis=1))
    cols = np.arange(d.shape[1])
    on = d[:, (cols % 8) == 7].mean()
    off = d[:, (cols % 8) != 7].mean() + 1e-6
    return float(on / off)


def illumination_unevenness(gray: np.ndarray) -> float:
    small = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)
    bg = cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    bg = cv2.GaussianBlur(bg, (9, 9), 0).astype(np.float32)
    mean = bg.mean() + 1e-6
    return float(np.clip((np.percentile(bg, 95) - np.percentile(bg, 5)) / mean, 0, 1))


def compute_quality(img: np.ndarray, dpi: float | None = None) -> QualityMetrics:
    gray_full = to_gray(img)
    h, w = gray_full.shape[:2]
    gray = _work(gray_full)
    ink = ink_mask(gray)
    ink_frac = float((ink > 0).mean())
    border = max(2, int(min(gray.shape) * 0.01))
    edge = np.concatenate(
        [ink[:border, :].ravel(), ink[-border:, :].ravel(), ink[:, :border].ravel(), ink[:, -border:].ravel()]
    )
    edge_frac = float((edge > 0).mean())
    return QualityMetrics(
        width_px=int(w),
        height_px=int(h),
        blur_laplacian_var=float(cv2.Laplacian(gray, cv2.CV_64F).var()),
        noise_sigma=noise_sigma(gray),
        contrast_std=float(gray.std()),
        brightness_mean=float(gray.mean()),
        dark_fraction=float((gray < 50).mean()),
        bright_fraction=float((gray > 245).mean()),
        illumination_unevenness=illumination_unevenness(gray),
        ink_fraction=ink_frac,
        edge_ink_fraction=edge_frac,
        blockiness=blockiness(gray),
        estimated_dpi=dpi,
    )
