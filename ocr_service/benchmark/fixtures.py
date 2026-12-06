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

# A made-up bilingual ID card (no real person). Wide word gaps like real cards,
# which split one value into several OCR boxes.
ID_CARD_LINES = [
    "গণপ্রজাতন্ত্রী বাংলাদেশ সরকার",
    "Government of the People's Republic of Bangladesh",
    "National ID Card / জাতীয় পরিচয় পত্র",
    "নাম: করিম হাসান",
    "Name: KARIM HASAN",
    "পিতা: মোঃ আব্দুল মালেক",
    "মাতা: রহিমা     বেগম",
    "Date of Birth: 05 Mar 1990",
    "ID NO: 1234567890",
]
ID_CARD_FIELDS = {
    "নাম": "করিম হাসান", "Name": "KARIM HASAN", "পিতা": "মোঃ আব্দুল মালেক", "মাতা": "রহিমা বেগম",
    "Date of Birth": "05 Mar 1990", "ID NO": "1234567890",
}


def render_id_card(w: int = 1600, h: int = 1000) -> np.ndarray:
    """Card layout: title block centred, photo box on the left, label: value rows."""
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([40, 40, w - 40, h - 40], outline="black", width=4)
    d.line([40, 250, w - 40, 250], fill="black", width=3)
    d.ellipse([70, 70, 230, 230], outline="black", width=4)  # seal
    d.rectangle([90, 300, 400, 680], outline="black", width=3)  # photo frame
    title = ImageFont.truetype(FONT, 52)
    sub = ImageFont.truetype(FONT, 40)
    body = ImageFont.truetype(FONT, 46)
    d.text((w // 2 + 60, 100), ID_CARD_LINES[0], font=title, fill="black", anchor="mm")
    d.text((w // 2 + 60, 160), ID_CARD_LINES[1], font=sub, fill="black", anchor="mm")
    d.text((w // 2 + 60, 215), ID_CARD_LINES[2], font=sub, fill="black", anchor="mm")
    y = 300
    for line in ID_CARD_LINES[3:]:
        d.text((460, y), line, font=body, fill="black")
        y += 95
    return np.asarray(img)[:, :, ::-1].copy()


ID_CARD_BACK_LINES = [
    "এই কার্ডটি গণপ্রজাতন্ত্রী বাংলাদেশ সরকারের সম্পত্তি। কার্ডটি ব্যবহারকারী ব্যতীত অন্য",
    "কোথাও পাওয়া গেলে নিকটস্থ পোস্ট অফিসে জমা দেবার জন্য অনুরোধ করা হলো।",
    "ঠিকানা: বাসা/হোল্ডিং: ১২, করিম মঞ্জিল, ২য় তলা,",
    "গ্রাম/রাস্তা: কলেজ রোড, ডাকঘর: ময়মনসিংহ",
    "২২০০, ময়মনসিংহ সদর, ময়মনসিংহ সিটি কর্পোরেশন, ময়মনসিংহ",
    "প্রদানকারী কর্তৃপক্ষের স্বাক্ষর      প্রদানের তারিখ: ১৪/০৫/২০০৮",
]


def render_id_card_back(w: int = 1600, h: int = 1000) -> np.ndarray:
    """Back of the card: the notice, the address under ঠিকানা, the issuer line and a barcode-like band.
    The address is fictional."""
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([40, 40, w - 40, h - 40], outline="black", width=4)
    body = ImageFont.truetype(FONT, 40)
    d.text((80, 80), ID_CARD_BACK_LINES[0], font=body, fill="black")
    d.text((80, 140), ID_CARD_BACK_LINES[1], font=body, fill="black")
    d.line([40, 210, w - 40, 210], fill="black", width=3)
    d.text((70, 240), ID_CARD_BACK_LINES[2], font=body, fill="black")
    d.text((230, 305), ID_CARD_BACK_LINES[3], font=body, fill="black")
    d.text((230, 370), ID_CARD_BACK_LINES[4], font=body, fill="black")
    d.line([40, 450, w - 40, 450], fill="black", width=3)
    d.text((80, 720), ID_CARD_BACK_LINES[5], font=body, fill="black")
    rng = np.random.default_rng(3)
    x = 80
    while x < w - 100:  # barcode-like band
        bw = int(rng.integers(2, 7))
        d.rectangle([x, 800, x + bw, 920], fill="black")
        x += bw + int(rng.integers(2, 8))
    return np.asarray(img)[:, :, ::-1].copy()


def degrade_photocopy(img: np.ndarray) -> tuple[np.ndarray, dict]:
    """Phone photo of a worn photocopy: grey paper, uneven light, low contrast, blur, noise, JPEG, low resolution."""
    rng = np.random.default_rng(11)
    params = {"contrast_range": [70, 185], "light_gradient_min": 0.75, "gaussian_sigma": 1.8,
              "noise_std": 9, "scale": 0.45, "jpeg_quality": 35}
    f = img.astype(np.float32) / 255.0
    f = 70 + f * (185 - 70)  # washed-out blacks, grey paper
    h, w = f.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    light = 0.75 + 0.25 * (1 - ((xx / w - 0.7) ** 2 + (yy / h - 0.3) ** 2))
    f = f * light[:, :, None]
    f = cv2.GaussianBlur(f, (0, 0), params["gaussian_sigma"])
    f = f + rng.normal(0, params["noise_std"], f.shape)
    out = np.clip(f, 0, 255).astype(np.uint8)
    out = cv2.resize(out, None, fx=params["scale"], fy=params["scale"], interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, params["jpeg_quality"]])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR), params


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
    card = render_id_card()
    card_lines = [" ".join(line.split()) for line in ID_CARD_LINES]
    cv2.imwrite(str(out_dir / "id_card_clean.png"), card)
    cases.append(Case("id_card_clean", "id_card_clean.png", card_lines, "clean", fields=ID_CARD_FIELDS))
    poor, params = degrade_photocopy(card)
    cv2.imwrite(str(out_dir / "id_card_poor.jpg"), poor)
    cases.append(Case("id_card_poor", "id_card_poor.jpg", card_lines, "photocopy_photo", params, ID_CARD_FIELDS))
    (out_dir / "manifest.json").write_text(json.dumps(
        {"generator": "ocr_service.benchmark.fixtures", "font": Path(FONT).name,
         "privacy": "synthetic text only; no real documents",
         "cases": [asdict(c) for c in cases]}, ensure_ascii=False, indent=2), encoding="utf-8")
    return cases
