"""Automatic image clean-up before text recognition, and manual adjustments.

The original image is never changed: every function returns a new image.
`auto_enhance` measures the page (blur, contrast, noise, lighting, resolution,
skew) and applies only the steps the measurements call for, recording each
step so the result can say exactly what was done. `apply_adjustments` applies
the user's own settings from the app's Adjust panel.

Coordinates: enhancement may upscale (uniform, so normalised coordinates are
unchanged) and may straighten the page. When it straightens, the returned
`Geometry` maps boxes found on the enhanced image back to the original.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from ..domain.models import BBox
from .deskew import estimate_skew
from .quality import noise_sigma, to_gray

TARGET_TEXT_HEIGHT = 34  # px; EasyOCR reads best with text roughly this tall
MAX_UPSCALE = 3.0
MAX_PIXELS = 24_000_000


@dataclass
class Geometry:
    """Maps normalised coordinates on the enhanced image back to the original."""
    angle_deg: float = 0.0  # the enhanced image was rotated by this (counter-clockwise)
    src_w: int = 0
    src_h: int = 0

    def to_original(self, b: BBox) -> BBox:
        if abs(self.angle_deg) < 1e-6:
            return b
        w, h = self.src_w, self.src_h
        m = cv2.getRotationMatrix2D((w / 2, h / 2), self.angle_deg, 1.0)  # same canvas size as rotation used
        inv = cv2.invertAffineTransform(m)
        pts = np.array([[b.x0 * w, b.y0 * h], [b.x1 * w, b.y0 * h], [b.x1 * w, b.y1 * h], [b.x0 * w, b.y1 * h]])
        mapped = pts @ inv[:, :2].T + inv[:, 2]
        xs, ys = np.clip(mapped[:, 0], 0, w), np.clip(mapped[:, 1], 0, h)
        return BBox.from_pixels(float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()), w, h)


@dataclass
class EnhanceReport:
    steps: list[str] = field(default_factory=list)
    measurements: dict = field(default_factory=dict)
    scale: float = 1.0
    geometry: Geometry = field(default_factory=Geometry)


def estimate_text_height(gray: np.ndarray) -> Optional[float]:
    """Median height (px) of letter-sized dark blobs, or None if there is too little text."""
    g = gray
    f = 1.0
    if max(g.shape) > 2500:
        f = 2500 / max(g.shape)
        g = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    bw = cv2.adaptiveThreshold(cv2.GaussianBlur(g, (3, 3), 0), 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                               cv2.THRESH_BINARY_INV, 31, 12)
    n, _, stats, _ = cv2.connectedComponentsWithStats(bw, 8)
    hs = []
    H, W = g.shape
    for i in range(1, n):
        x, y, w, h, a = stats[i]
        if 4 <= h <= H * 0.15 and w <= W * 0.3 and a >= 8 and 0.1 <= w / max(h, 1) <= 8:
            hs.append(h)
    if len(hs) < 15:
        return None
    return float(np.median(hs)) / f


def _background(gray: np.ndarray, text_h: float) -> np.ndarray:
    """Paper brightness estimate: text removed by a large closing, then smoothed."""
    k = int(max(15, min(151, text_h * 3))) | 1
    small_f = 1.0
    g = gray
    if max(g.shape) > 1600:
        small_f = 1600 / max(g.shape)
        g = cv2.resize(g, None, fx=small_f, fy=small_f, interpolation=cv2.INTER_AREA)
        k = max(15, int(k * small_f)) | 1
    bg = cv2.morphologyEx(g, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    bg = cv2.GaussianBlur(bg, (0, 0), k / 2)
    if small_f != 1.0:
        bg = cv2.resize(bg, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_LINEAR)
    return bg


def _stretch(gray: np.ndarray, lo_pct: float = 0.5, hi_pct: float = 99.5) -> np.ndarray:
    lo, hi = np.percentile(gray, [lo_pct, hi_pct])
    if hi - lo < 10:
        return gray
    out = (gray.astype(np.float32) - lo) * (255.0 / (hi - lo))
    return np.clip(out, 0, 255).astype(np.uint8)


def sharpness(gray: np.ndarray, text_h: Optional[float]) -> float:
    """Edge strength normalised for text size: Laplacian std / contrast. ~>0.35 is crisp."""
    g = gray.astype(np.float32)
    contrast = max(10.0, float(np.percentile(g, 95) - np.percentile(g, 5)))
    lap = cv2.Laplacian(g, cv2.CV_32F, ksize=3)
    edge = np.abs(lap)
    strong = edge[edge > np.percentile(edge, 90)]
    return float(strong.mean() / contrast) if strong.size else 0.0


def auto_enhance(img: np.ndarray, allow_deskew: bool = True) -> tuple[np.ndarray, EnhanceReport]:
    """Clean up a page for reading. Returns (grayscale-as-BGR image, report)."""
    rep = EnhanceReport()
    gray = to_gray(img)
    h, w = gray.shape
    text_h = estimate_text_height(gray)
    rep.measurements["text_height_px"] = round(text_h, 1) if text_h else None

    # 1. resolution: make text about TARGET_TEXT_HEIGHT px tall
    f = 1.0
    if text_h and text_h < TARGET_TEXT_HEIGHT * 0.8:
        f = min(MAX_UPSCALE, TARGET_TEXT_HEIGHT / text_h)
    elif text_h is None and min(h, w) < 1000:
        f = min(MAX_UPSCALE, 1400 / max(1, min(h, w)))
    if h * w * f * f > MAX_PIXELS:
        f = max(1.0, (MAX_PIXELS / (h * w)) ** 0.5)
    if f > 1.05:
        gray = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        rep.steps.append(f"upscaled x{f:.2f}")
        rep.scale = f
        text_h = text_h * f if text_h else None
    th = text_h or 30.0

    # 2. noise
    sigma = noise_sigma(gray)
    rep.measurements["noise_sigma"] = round(sigma, 2)
    if sigma > 4.0:
        strength = float(min(18.0, 3.0 + sigma * 1.1))
        gray = cv2.fastNlMeansDenoising(gray, None, h=strength, templateWindowSize=7, searchWindowSize=21)
        rep.steps.append(f"noise removed (strength {strength:.0f})")

    # 3. lighting and paper colour: divide by the paper brightness
    bg = _background(gray, th)
    spread = float(np.percentile(bg, 95) - np.percentile(bg, 5))
    paper = float(np.median(bg))
    rep.measurements["paper_brightness"] = round(paper, 1)
    rep.measurements["light_unevenness"] = round(spread, 1)
    if spread > 12 or paper < 225:
        gray = np.clip(gray.astype(np.float32) / np.maximum(bg.astype(np.float32), 1.0) * 255.0, 0, 255).astype(np.uint8)
        rep.steps.append("lighting evened and paper whitened")

    # 4. black and white levels (contrast)
    lo, hi = np.percentile(gray, [0.5, 99.5])
    rep.measurements["levels"] = [round(float(lo), 1), round(float(hi), 1)]
    if lo > 25 or hi < 230:
        gray = _stretch(gray)
        rep.steps.append("black and white levels stretched")

    # 5. sharpness
    sharp = sharpness(gray, th)
    rep.measurements["sharpness"] = round(sharp, 3)
    if sharp < 0.45:
        sig = float(np.clip(th / 18.0, 0.8, 2.5))
        amount = float(np.clip((0.45 - sharp) * 4.0, 0.5, 1.6))
        blur = cv2.GaussianBlur(gray, (0, 0), sig)
        gray = cv2.addWeighted(gray, 1 + amount, blur, -amount, 0)
        rep.steps.append(f"sharpened (amount {amount:.1f})")

    # 6. straighten
    if allow_deskew:
        est = estimate_skew(gray)
        if est.angle_deg is not None and 0.4 <= abs(est.angle_deg) <= 15 and est.confidence >= 0.2:
            gh, gw = gray.shape
            m = cv2.getRotationMatrix2D((gw / 2, gh / 2), -est.angle_deg, 1.0)
            gray = cv2.warpAffine(gray, m, (gw, gh), flags=cv2.INTER_CUBIC, borderValue=255)
            rep.geometry = Geometry(angle_deg=-est.angle_deg, src_w=gw, src_h=gh)
            rep.steps.append(f"straightened by {est.angle_deg:+.1f} degrees")

    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR), rep


# ---- manual adjustments (the app's Adjust panel) ------------------------------

@dataclass
class Adjustments:
    """All values are neutral at their defaults."""
    brightness: float = 0.0  # -100..100
    contrast: float = 0.0  # -100..100
    gamma: float = 1.0  # 0.2..3
    black_level: int = 0  # 0..254: input level mapped to black
    white_level: int = 255  # 1..255: input level mapped to white
    saturation: float = 0.0  # -100..100 (-100 = grey)
    hue: float = 0.0  # -180..180 degrees
    sharpen: float = 0.0  # 0..100
    denoise: float = 0.0  # 0..100
    upscale: float = 1.0  # 1..3
    grayscale: bool = False
    threshold: Optional[int] = None  # 0..255: pure black and white
    auto: bool = False  # run auto_enhance first

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "Adjustments":
        a = cls()
        for k, v in (d or {}).items() if isinstance(d, dict) else ():
            if k not in cls.__dataclass_fields__ or v is None:
                continue
            try:  # ignore values of the wrong type instead of failing the request
                if k in ("grayscale", "auto"):
                    v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes")
                elif k in ("black_level", "white_level", "threshold"):
                    v = int(float(v))
                else:
                    v = float(v)
            except (TypeError, ValueError):
                continue
            if isinstance(v, float) and not np.isfinite(v):
                continue
            setattr(a, k, v)
        a.brightness = float(np.clip(a.brightness, -100, 100))
        a.contrast = float(np.clip(a.contrast, -100, 100))
        a.gamma = float(np.clip(a.gamma, 0.2, 3.0))
        a.black_level = int(np.clip(a.black_level, 0, 254))
        a.white_level = int(np.clip(a.white_level, a.black_level + 1, 255))
        a.saturation = float(np.clip(a.saturation, -100, 100))
        a.hue = float(np.clip(a.hue, -180, 180))
        a.sharpen = float(np.clip(a.sharpen, 0, 100))
        a.denoise = float(np.clip(a.denoise, 0, 100))
        a.upscale = float(np.clip(a.upscale, 1.0, 3.0))
        a.threshold = None if a.threshold is None else int(np.clip(a.threshold, 0, 255))
        a.grayscale = bool(a.grayscale)
        a.auto = bool(a.auto)
        return a

    def is_neutral(self) -> bool:
        return self == Adjustments()

    def describe(self) -> list[str]:
        base = Adjustments()
        return [f"{k}={v}" for k, v in self.__dict__.items() if getattr(base, k) != v]


def apply_adjustments(img: np.ndarray, adj: Adjustments) -> np.ndarray:
    out = img if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if adj.auto:
        out, _ = auto_enhance(out, allow_deskew=False)
    if adj.upscale > 1.01:
        out = cv2.resize(out, None, fx=adj.upscale, fy=adj.upscale, interpolation=cv2.INTER_CUBIC)
    if adj.denoise > 0:
        hval = 3 + adj.denoise * 0.17
        out = cv2.fastNlMeansDenoisingColored(out, None, hval, hval, 7, 21)
    if adj.hue != 0 or adj.saturation != 0:
        hsv = cv2.cvtColor(out, cv2.COLOR_BGR2HSV).astype(np.float32)
        hsv[:, :, 0] = (hsv[:, :, 0] + adj.hue / 2.0) % 180
        hsv[:, :, 1] = np.clip(hsv[:, :, 1] * (1 + adj.saturation / 100.0), 0, 255)
        out = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    if adj.grayscale or adj.threshold is not None:
        out = cv2.cvtColor(cv2.cvtColor(out, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    f = out.astype(np.float32)
    if adj.black_level != 0 or adj.white_level != 255:
        f = (f - adj.black_level) * (255.0 / (adj.white_level - adj.black_level))
    if adj.contrast != 0:
        c = (100 + adj.contrast) / 100.0
        f = (f - 128) * c * c + 128 if adj.contrast > 0 else (f - 128) * c + 128
    if adj.brightness != 0:
        f = f + adj.brightness * 1.28
    f = np.clip(f, 0, 255)
    if adj.gamma != 1.0:
        f = 255.0 * (f / 255.0) ** (1.0 / adj.gamma)
    out = f.astype(np.uint8)
    if adj.sharpen > 0:
        amount = adj.sharpen / 50.0
        blur = cv2.GaussianBlur(out, (0, 0), 1.2)
        out = cv2.addWeighted(out, 1 + amount, blur, -amount, 0)
    if adj.threshold is not None:
        g = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)
        _, bw = cv2.threshold(g, adj.threshold, 255, cv2.THRESH_BINARY)
        out = cv2.cvtColor(bw, cv2.COLOR_GRAY2BGR)
    return out
