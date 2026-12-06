"""Safe, configurable enhancement operations.

Every function returns a NEW array and never modifies its input.
Colour is preserved unless the operation is explicitly a binarisation.
"""
from __future__ import annotations

import cv2
import numpy as np

from .quality import to_gray


def clahe(img: np.ndarray, clip_limit: float = 2.0, tile: int = 8) -> np.ndarray:
    op = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(tile, tile))
    if img.ndim == 2:
        return op.apply(img)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    return cv2.cvtColor(cv2.merge((op.apply(l), a, b)), cv2.COLOR_LAB2BGR)


def normalize_illumination(img: np.ndarray, kernel_frac: float = 0.05) -> np.ndarray:
    """Divide by an estimated background to flatten lighting and soft shadows."""
    h, w = img.shape[:2]
    k = max(15, int(min(h, w) * kernel_frac) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))

    def flat(ch: np.ndarray) -> np.ndarray:
        bg = cv2.morphologyEx(ch, cv2.MORPH_CLOSE, kernel)
        bg = cv2.medianBlur(bg, 21)
        out = cv2.divide(ch, bg, scale=255)
        return out

    if img.ndim == 2:
        return flat(img)
    return cv2.merge([flat(c) for c in cv2.split(img)])


def remove_shadows(img: np.ndarray) -> np.ndarray:
    """Shadow removal via per-channel background division with dilation."""
    def one(ch: np.ndarray) -> np.ndarray:
        dil = cv2.dilate(ch, np.ones((7, 7), np.uint8))
        bg = cv2.medianBlur(dil, 21)
        diff = 255 - cv2.absdiff(ch, bg)
        return cv2.normalize(diff, None, 0, 255, cv2.NORM_MINMAX)

    if img.ndim == 2:
        return one(img)
    return cv2.merge([one(c) for c in cv2.split(img)])


def denoise(img: np.ndarray, strength: int = 7) -> np.ndarray:
    if img.ndim == 2:
        return cv2.fastNlMeansDenoising(img, None, strength, 7, 21)
    return cv2.fastNlMeansDenoisingColored(img, None, strength, strength, 7, 21)


def upscale(img: np.ndarray, factor: float) -> np.ndarray:
    h, w = img.shape[:2]
    return cv2.resize(img, (int(w * factor), int(h * factor)), interpolation=cv2.INTER_CUBIC)


def binarize_conservative(img: np.ndarray, block: int = 35, c: int = 10) -> np.ndarray:
    """Adaptive Gaussian threshold with a mild offset; output is greyscale 0/255."""
    gray = to_gray(img)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block | 1, c)


def find_page_quad(img: np.ndarray, min_area_frac: float = 0.35) -> tuple[np.ndarray | None, float]:
    """Find a page outline (4 corners). Returns (corners, confidence)."""
    gray = to_gray(img)
    h, w = gray.shape
    scale = 800 / max(h, w) if max(h, w) > 800 else 1.0
    small = cv2.resize(gray, (int(w * scale), int(h * scale))) if scale != 1.0 else gray
    edges = cv2.Canny(cv2.GaussianBlur(small, (5, 5), 0), 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area_total = small.shape[0] * small.shape[1]
    best, best_area = None, 0.0
    for cnt in contours:
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        area = cv2.contourArea(approx)
        if len(approx) == 4 and cv2.isContourConvex(approx) and area > best_area:
            best, best_area = approx, area
    if best is None or best_area < min_area_frac * area_total:
        return None, 0.0
    frac = best_area / area_total
    # A quad covering ~the whole frame means "already cropped": low value.
    conf = float(np.clip((0.97 - frac) * 4, 0.0, 1.0)) if frac > 0.85 else float(np.clip(frac, 0.0, 1.0))
    return (best.reshape(4, 2).astype(np.float32) / scale), conf


def _order_corners(pts: np.ndarray) -> np.ndarray:
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype=np.float32)


def perspective_correct(img: np.ndarray, corners: np.ndarray) -> np.ndarray:
    tl, tr, br, bl = _order_corners(corners)
    wa, wb = np.linalg.norm(br - bl), np.linalg.norm(tr - tl)
    ha, hb = np.linalg.norm(tr - br), np.linalg.norm(tl - bl)
    W, H = int(max(wa, wb)), int(max(ha, hb))
    dst = np.array([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]], dtype=np.float32)
    m = cv2.getPerspectiveTransform(np.array([tl, tr, br, bl], dtype=np.float32), dst)
    return cv2.warpPerspective(img, m, (W, H), flags=cv2.INTER_CUBIC)
