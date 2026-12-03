"""Generate the synthetic benchmark set with known ground truth.

Every image is rendered from text in this file, so the expected output is
exact. No real or sensitive documents. Degradations are applied with fixed
parameters so runs are repeatable.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..preprocessing.deskew import rotate

FONT = "/usr/share/fonts/truetype/freefont/FreeSans.ttf"  # has Latin + Bengali glyphs

EN_LINES = [
    "Loan account statement for December",
    "Customer name: Rahim Uddin",
    "Sanctioned amount 125000 Taka",
    "Monthly installment 5250 Taka",
    "Outstanding balance 98750 Taka",
]
BN_LINES = [
    "ঋণ হিসাবের বিবরণী",
    "গ্রাহকের নাম রহিম উদ্দিন",
    "মঞ্জুরকৃত টাকা ১২৫০০০",
    "মাসিক কিস্তি ৫২৫০ টাকা",
]


@dataclass
class Case:
    case_id: str
    file: str
    lines: list[str]
    degradation: str
    params: dict = field(default_factory=dict)
    fields: dict = field(default_factory=dict)


def render(lines: list[str], size: int = 34, w: int = 1240, h: int = 1754) -> np.ndarray:
    font = ImageFont.truetype(FONT, size)
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    y = 120
    for line in lines:
        d.text((100, y), line, font=font, fill="black")
        y += int(size * 2.2)
    return np.asarray(img)[:, :, ::-1].copy()


def degrade(img: np.ndarray, kind: str) -> tuple[np.ndarray, dict]:
    rng = np.random.default_rng(7)
    if kind == "clean":
        return img, {}
    if kind == "blur":
        return cv2.GaussianBlur(img, (0, 0), 2.0), {"gaussian_sigma": 2.0}
    if kind == "noise":
        n = rng.normal(0, 25, img.shape)
        return np.clip(img.astype(np.float32) + n, 0, 255).astype(np.uint8), {"gaussian_noise_std": 25}
    if kind == "skew":
        return rotate(img, 4.0), {"angle_deg": 4.0}
    if kind == "low_res":
        s = cv2.resize(img, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA)
        return s, {"scale": 0.4}
    if kind == "shadow":
        h, w = img.shape[:2]
        g = np.tile(np.linspace(0.35, 1.0, w, dtype=np.float32), (h, 1))[:, :, None]
        return (img.astype(np.float32) * g).astype(np.uint8), {"gradient_min": 0.35}
    if kind == "jpeg":
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 15])
        return cv2.imdecode(buf, cv2.IMREAD_COLOR), {"jpeg_quality": 15}
    raise ValueError(kind)


DEGRADATIONS = ["clean", "blur", "noise", "skew", "low_res", "shadow", "jpeg"]


def build(out_dir: Path) -> list[Case]:
    out_dir.mkdir(parents=True, exist_ok=True)
    cases: list[Case] = []
    for lang, lines in (("en", EN_LINES), ("bn", BN_LINES)):
        base = render(lines)
        for kind in DEGRADATIONS:
            img, params = degrade(base, kind)
            name = f"{lang}_{kind}.png"
            cv2.imwrite(str(out_dir / name), img)
            cases.append(Case(f"{lang}_{kind}", name, lines, kind, params))
    blank = np.full((1754, 1240, 3), 255, np.uint8)
    cv2.imwrite(str(out_dir / "blank.png"), blank)
    cases.append(Case("blank", "blank.png", [], "blank"))
    form_lines = ["Applicant Name: Rahim Uddin", "Loan Amount: 125000", "Date: 25/12/2026", "Branch: Mymensingh"]
    cv2.imwrite(str(out_dir / "form_fields.png"), render(form_lines))
    cases.append(Case("form_fields", "form_fields.png", form_lines, "clean",
                      fields={"Applicant Name": "Rahim Uddin", "Loan Amount": "125000",
                              "Date": "25/12/2026", "Branch": "Mymensingh"}))
    (out_dir / "manifest.json").write_text(json.dumps(
        {"generator": "ocr_service.benchmark.fixtures", "font": Path(FONT).name,
         "privacy": "synthetic text only; no real documents",
         "cases": [asdict(c) for c in cases]}, ensure_ascii=False, indent=2), encoding="utf-8")
    return cases
