"""Make made-up loan and land papers for testing the Document Analyzer.

Every page is drawn from the text in this file, so the expected text and
fields are exact. All people, numbers, banks and places are invented.
Run:  python make_papers.py OUT_DIR FONT_DIR
FONT_DIR must hold HindSiliguri-Regular.ttf and HindSiliguri-SemiBold.ttf
(the app's own fonts under assets/fonts). English pages use FreeSans.
"""
from __future__ import annotations

import csv
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont

W, H = 1240, 1754            # same page size as the repo's benchmark (A4 at 150 dpi)
FREESANS = "/usr/share/fonts/truetype/freefont/FreeSans.ttf"
FREESANS_B = "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"

BANNER = ["নমুনা কাগজ — কাল্পনিক তথ্য, আসল নয়",
          "SAMPLE — fictional data for testing, not a real document"]
FOOTER_BN = "পরীক্ষার জন্য তৈরি। কোনো বাস্তব ব্যক্তি, জমি বা ব্যাংকের সাথে সম্পর্ক নেই।"
FOOTER_EN = "Made for software testing. No link to any real person, land or bank."


@dataclass
class Paper:
    paper_id: str
    doc_type: str
    language: str
    template: str | None       # built-in template id in ocr_service/loan/check.py, if any
    blocks: list               # (kind, ...) see draw()
    bangla: bool


@dataclass
class Case:                    # same fields as ocr_service/benchmark/fixtures.Case, plus extras
    case_id: str
    file: str
    lines: list[str]
    degradation: str
    params: dict = field(default_factory=dict)
    fields: dict = field(default_factory=dict)
    paper_id: str = ""
    doc_type: str = ""
    language: str = ""
    template: str | None = None
    field_keys: dict = field(default_factory=dict)


# ---------------------------------------------------------------- the made-up people and land
# Borrower and land chain are the same across all papers, so a whole-file check can compare them.

def F(label, value, key=None):
    return ("field", label, value, key)


LOAN_APP_EN = Paper("loan_application_en", "loan_application", "en", "loan_application", [
    ("title", "Nirjhor Bank PLC (fictional)"),
    ("sub", "Shaplapur Branch, Mymensingh"),
    ("title", "LOAN APPLICATION FORM"),
    ("gap", 10),
    F("Applicant Name", "Md. Shafiqul Islam", "name"),
    F("Father's Name", "Md. Abdul Jalil", "father"),
    F("Mother's Name", "Rokeya Begum", "mother"),
    F("Date of Birth", "12/08/1985", "date_of_birth"),
    F("NID No", "9990012345", "nid"),
    F("Mobile No", "01900000001", "mobile"),
    F("Address", "Vill. Nilkantapur, Shaplapur, Mymensingh", "address"),
    F("Occupation", "Poultry Farmer", "occupation"),
    F("Monthly Income", "45,000", "monthly_income"),
    F("Loan Amount", "350,000", "loan_amount"),
    F("In Words", "Three Lakh Fifty Thousand Taka Only", "amount_in_words"),
    F("Purpose of Loan", "Poultry shed expansion", "loan_purpose"),
    F("Loan Tenure", "36 months", "tenure"),
    F("Account No", "1001000012345", "account_no"),
    F("Guarantor Name", "Kamal Hossain", "guarantor"),
    F("Branch", "Shaplapur", "branch"),
    F("Date", "10/11/2026", "date"),
    ("gap", 30),
    ("line", "Applicant's signature: ____________________"),
], bangla=False)

LOAN_APP_BN = Paper("loan_application_bn", "loan_application", "bn", "loan_application", [
    ("title", "নির্ঝর ব্যাংক পিএলসি (কাল্পনিক)"),
    ("sub", "শাপলাপুর শাখা, ময়মনসিংহ"),
    ("title", "ঋণের আবেদনপত্র"),
    ("gap", 10),
    F("আবেদনকারীর নাম", "মোঃ শফিকুল ইসলাম", "name"),
    F("পিতার নাম", "মোঃ আব্দুল জলিল", "father"),
    F("মাতার নাম", "রোকেয়া বেগম", "mother"),
    F("জন্ম তারিখ", "১২/০৮/১৯৮৫", "date_of_birth"),
    F("জাতীয় পরিচয়পত্র নম্বর", "৯৯৯০০১২৩৪৫", "nid"),
    F("মোবাইল নম্বর", "০১৯০০০০০০০১", "mobile"),
    F("ঠিকানা", "গ্রাম নীলকান্তপুর, শাপলাপুর, ময়মনসিংহ", "address"),
    F("পেশা", "পোল্ট্রি খামারি", "occupation"),
    F("মাসিক আয়", "৪৫,০০০ টাকা", "monthly_income"),
    F("ঋণের পরিমাণ", "৩,৫০,০০০ টাকা", "loan_amount"),
    F("টাকা (কথায়)", "তিন লক্ষ পঞ্চাশ হাজার টাকা মাত্র", "amount_in_words"),
    F("ঋণের উদ্দেশ্য", "পোল্ট্রি শেড সম্প্রসারণ", "loan_purpose"),
    F("ঋণের মেয়াদ", "৩৬ মাস", "tenure"),
    F("হিসাব নম্বর", "১০০১০০০০১২৩৪৫", "account_no"),
    F("জামিনদারের নাম", "কামাল হোসেন", "guarantor"),
    F("শাখা", "শাপলাপুর", "branch"),
    F("তারিখ", "১০/১১/২০২৬", "date"),
    ("gap", 30),
    ("line", "আবেদনকারীর স্বাক্ষর: ____________________"),
], bangla=True)

SANCTION_EN = Paper("sanction_letter_en", "sanction_letter", "en", "sanction_letter", [
    ("title", "Nirjhor Bank PLC (fictional)"),
    ("sub", "Shaplapur Branch, Mymensingh"),
    ("gap", 10),
    ("line", "Ref: NBP/SHP/LN/2026/0417"),
    F("Date", "24/11/2026", "date"),
    ("line", "To: Md. Shafiqul Islam, Vill. Nilkantapur, Shaplapur, Mymensingh"),
    ("line", "Subject: Sanction of Term Loan"),
    ("line", "Dear Sir, we are pleased to sanction the loan below on the terms of this letter."),
    ("gap", 10),
    F("Customer Name", "Md. Shafiqul Islam", "name"),
    F("Account No", "1001000012345", "account_no"),
    F("Sanctioned Amount", "350,000", "loan_amount"),
    F("In Words", "Three Lakh Fifty Thousand Taka Only", "amount_in_words"),
    F("Rate of Interest", "12% per annum", "interest_rate"),
    F("Loan Tenure", "36 months", "tenure"),
    F("Monthly Installment", "11,625", "installment"),
    F("Branch", "Shaplapur", "branch"),
    ("gap", 10),
    ("line", "Security: mortgage of 41 decimal land, Khatian No 856, Mouza Nilkantapur."),
    ("line", "Please sign the copy of this letter to accept the terms."),
    ("gap", 30),
    ("line", "Branch Manager, Shaplapur Branch"),
], bangla=False)

KHATIAN_BN = Paper("khatian_bn", "land_record_khatian", "bn", None, [
    ("title", "বি.এস. খতিয়ানের তথ্য (নমুনা)"),
    ("gap", 10),
    F("খতিয়ান নং", "২১৭", "khatian_no"),
    F("মৌজা", "নীলকান্তপুর", "mouza"),
    F("জে.এল. নং", "৪৩", "jl_no"),
    F("উপজেলা", "শাপলাপুর", "upazila"),
    F("জেলা", "ময়মনসিংহ", "district"),
    F("মালিকের নাম", "মোঃ আব্দুল জলিল", "owner_name"),
    F("পিতা", "মৃত ইদ্রিস আলী", "father"),
    F("অংশ", "১.০০০", "share"),
    F("মোট জমি", "৪১ শতাংশ", "total_land"),
    ("gap", 20),
    ("table", [300, 420, 320], [
        ["দাগ নং", "জমির শ্রেণি", "পরিমাণ (শতাংশ)"],
        ["১০৪৫", "নাল", "৩৩"],
        ["১০৪৭", "ভিটি", "০৮"],
        ["মোট", "", "৪১"],
    ]),
], bangla=True)

MUTATION_BN = Paper("mutation_bn", "land_mutation_order", "bn", None, [
    ("title", "নামজারি ও জমাখারিজ আদেশ (নমুনা)"),
    ("sub", "ভূমি অফিস, শাপলাপুর (কাল্পনিক)"),
    ("gap", 10),
    F("মোকদ্দমা নং", "৮৪২/২০২৫-২৬", "case_no"),
    F("আবেদনকারীর নাম", "মোঃ শফিকুল ইসলাম", "name"),
    F("পিতার নাম", "মোঃ আব্দুল জলিল", "father"),
    F("মৌজা", "নীলকান্তপুর", "mouza"),
    F("জে.এল. নং", "৪৩", "jl_no"),
    F("পূর্বের খতিয়ান নং", "২১৭", "old_khatian_no"),
    F("নতুন খতিয়ান নং", "৮৫৬", "new_khatian_no"),
    F("দাগ নং", "১০৪৫, ১০৪৭", "dag_no"),
    F("জমির পরিমাণ", "৪১ শতাংশ", "land_area"),
    F("হস্তান্তরের সূত্র", "হেবা দলিল নং ৫৬৭৮/২০২৫", "transfer_basis"),
    F("আদেশের তারিখ", "১৫/০৯/২০২৫", "order_date"),
    ("gap", 10),
    ("line", "উপরের জমি আবেদনকারীর নামে নামজারি করা হলো।"),
    ("gap", 30),
    ("line", "অনুমোদনকারী: ____________________"),
], bangla=True)

DAKHILA_BN = Paper("dakhila_bn", "land_tax_receipt", "bn", None, [
    ("title", "ভূমি উন্নয়ন কর পরিশোধের রসিদ (নমুনা)"),
    ("sub", "ভূমি অফিস, শাপলাপুর (কাল্পনিক)"),
    ("gap", 10),
    F("রসিদ নং", "০০৪৫১২", "receipt_no"),
    F("হোল্ডিং নং", "৩১২", "holding_no"),
    F("খতিয়ান নং", "৮৫৬", "khatian_no"),
    F("মৌজা", "নীলকান্তপুর", "mouza"),
    F("মালিকের নাম", "মোঃ শফিকুল ইসলাম", "owner_name"),
    F("জমির পরিমাণ", "৪১ শতাংশ", "land_area"),
    F("অর্থবছর", "২০২৬-২৭", "fiscal_year"),
    F("বকেয়া", "০ টাকা", "arrears"),
    F("হাল দাবি", "২৪০ টাকা", "current_demand"),
    F("মোট আদায়", "২৪০ টাকা", "total_paid"),
    F("টাকা (কথায়)", "দুই শত চল্লিশ টাকা মাত্র", "amount_in_words"),
    F("পরিশোধের তারিখ", "০৫/১০/২০২৬", "payment_date"),
], bangla=True)

PAPERS = [LOAN_APP_EN, LOAN_APP_BN, SANCTION_EN, KHATIAN_BN, MUTATION_BN, DAKHILA_BN]


# ---------------------------------------------------------------- drawing

class Fonts:
    def __init__(self, font_dir: Path, bangla: bool):
        reg = str(font_dir / "HindSiliguri-Regular.ttf") if bangla else FREESANS
        bold = str(font_dir / "HindSiliguri-SemiBold.ttf") if bangla else FREESANS_B
        self.body = ImageFont.truetype(reg, 28)
        self.title = ImageFont.truetype(bold, 38)
        self.sub = ImageFont.truetype(reg, 30)
        self.banner = ImageFont.truetype(str(font_dir / "HindSiliguri-SemiBold.ttf"), 26)
        self.small = ImageFont.truetype(str(font_dir / "HindSiliguri-Regular.ttf"), 22)


def draw(p: Paper, font_dir: Path) -> tuple[Image.Image, list[str], dict, dict]:
    f = Fonts(font_dir, p.bangla)
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    lines: list[str] = []
    fields: dict = {}
    keys: dict = {}
    # banner: grey box with the sample marking in both languages
    d.rectangle([80, 50, W - 80, 160], fill=(225, 225, 225), outline="black", width=2)
    d.text((W // 2, 82), BANNER[0], font=f.banner, fill="black", anchor="mm")
    d.text((W // 2, 128), BANNER[1], font=f.banner, fill="black", anchor="mm")
    lines += BANNER
    y = 200
    step = 54
    for b in p.blocks:
        kind = b[0]
        if kind == "title":
            d.text((W // 2, y + 20), b[1], font=f.title, fill="black", anchor="mm"); y += 64; lines.append(b[1])
        elif kind == "sub":
            d.text((W // 2, y + 16), b[1], font=f.sub, fill="black", anchor="mm"); y += 56; lines.append(b[1])
        elif kind == "gap":
            y += b[1]
        elif kind == "line":
            d.text((100, y), b[1], font=f.body, fill="black"); y += step; lines.append(b[1])
        elif kind == "field":
            _, label, value, key = b
            text = f"{label}: {value}"
            d.text((100, y), text, font=f.body, fill="black"); y += step
            lines.append(text); fields[label] = value; keys[label] = key
        elif kind == "table":
            widths, rows = b[1], b[2]
            x0, rh = 100, 62
            xs = [x0]
            for w_ in widths:
                xs.append(xs[-1] + w_)
            for ri, row in enumerate(rows):
                top = y + ri * rh
                for ci, cell in enumerate(row):
                    d.rectangle([xs[ci], top, xs[ci + 1], top + rh], outline="black", width=2)
                    if cell:
                        d.text((xs[ci] + 20, top + 12), cell, font=f.body, fill="black")
                lines.append(" ".join(c for c in row if c))
            y += len(rows) * rh + 20
        else:
            raise ValueError(kind)
        if y > H - 140:
            raise ValueError(f"{p.paper_id}: page overflow at block {b}")
    footer = FOOTER_BN if p.bangla else FOOTER_EN
    d.text((W // 2, H - 70), footer, font=f.small, fill=(60, 60, 60), anchor="mm")
    lines.append(footer)
    return img, lines, fields, keys


# ---------------------------------------------------------------- damage (same settings as the repo's fixtures.py)

def rotate(img: np.ndarray, angle: float) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    return cv2.warpAffine(img, m, (nw, nh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=(255, 255, 255))


def photocopy(img: np.ndarray) -> tuple[np.ndarray, dict]:
    rng = np.random.default_rng(11)
    params = {"contrast_range": [70, 185], "light_gradient_min": 0.75, "gaussian_sigma": 1.8,
              "noise_std": 9, "scale": 0.45, "jpeg_quality": 35}
    fl = img.astype(np.float32) / 255.0
    fl = 70 + fl * (185 - 70)
    h, w = fl.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    light = 0.75 + 0.25 * (1 - ((xx / w - 0.7) ** 2 + (yy / h - 0.3) ** 2))
    fl = fl * light[:, :, None]
    fl = cv2.GaussianBlur(fl, (0, 0), params["gaussian_sigma"])
    fl = fl + rng.normal(0, params["noise_std"], fl.shape)
    out = np.clip(fl, 0, 255).astype(np.uint8)
    out = cv2.resize(out, None, fx=params["scale"], fy=params["scale"], interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, params["jpeg_quality"]])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR), params


def image_pdf(paths: list[Path], out: Path) -> None:
    doc = pymupdf.open()
    for pth in paths:
        page = doc.new_page(width=595, height=842)          # A4 in points
        page.insert_image(page.rect, filename=str(pth))
    doc.set_metadata({"title": out.stem, "subject": "SAMPLE - fictional test document", "creator": "make_papers.py"})
    doc.save(str(out), deflate=True)


# ---------------------------------------------------------------- build

def build(out: Path, font_dir: Path) -> list[Case]:
    imgs = out / "images"; pdfs = out / "pdf"
    for p_ in (imgs, pdfs):
        p_.mkdir(parents=True, exist_ok=True)
    cases: list[Case] = []
    clean_paths = []
    for p in PAPERS:
        pil, lines, fields, keys = draw(p, font_dir)
        base = cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)
        meta = dict(paper_id=p.paper_id, doc_type=p.doc_type, language=p.language, template=p.template,
                    field_keys=keys)
        clean = imgs / f"{p.paper_id}_clean.png"
        cv2.imwrite(str(clean), base); clean_paths.append(clean)
        cases.append(Case(f"{p.paper_id}_clean", f"images/{clean.name}", lines, "clean", {}, fields, **meta))
        sk = imgs / f"{p.paper_id}_skew.png"
        cv2.imwrite(str(sk), rotate(base, 4.0))
        cases.append(Case(f"{p.paper_id}_skew", f"images/{sk.name}", lines, "skew", {"angle_deg": 4.0}, fields, **meta))
        pc_img, params = photocopy(base)
        pc = imgs / f"{p.paper_id}_photocopy.jpg"
        cv2.imwrite(str(pc), pc_img)
        cases.append(Case(f"{p.paper_id}_photocopy", f"images/{pc.name}", lines, "photocopy_photo", params, fields, **meta))
        pdf = pdfs / f"{p.paper_id}_scanned.pdf"
        image_pdf([clean], pdf)
        cases.append(Case(f"{p.paper_id}_scanned_pdf", f"pdf/{pdf.name}", lines, "clean", {"pdf": "image only, 1 page"},
                          fields, **meta))
    bundle = pdfs / "loan_file_bundle_scanned.pdf"
    image_pdf(clean_paths, bundle)
    (out / "manifest.json").write_text(json.dumps({
        "generator": "make_papers.py", "page_size_px": [W, H],
        "fonts": ["HindSiliguri (Bangla pages and banner)", "FreeSans (English pages)"],
        "privacy": "made-up text only; every person, number, bank, office and mouza is invented",
        "how_fields_are_compared": "label exactly as printed -> value exactly as printed (whitespace collapsed), "
                                   "as ocr_service/benchmark/run.py does; field_keys maps each label to its "
                                   "KNOWN_LABELS key, or to a new land key where the app has none yet",
        "bundle": {"file": f"pdf/{bundle.name}", "pages_in_order": [p.paper_id for p in PAPERS]},
        "cases": [asdict(c) for c in cases]}, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(out / "expected_fields.csv", "w", newline="", encoding="utf-8-sig") as fh:
        wr = csv.writer(fh)
        wr.writerow(["paper_id", "doc_type", "language", "template", "label", "key", "value"])
        for p in PAPERS:
            c = next(c for c in cases if c.paper_id == p.paper_id)
            for label, value in c.fields.items():
                wr.writerow([p.paper_id, p.doc_type, p.language, p.template or "", label, c.field_keys[label] or "", value])
    # one-page overview of all clean pages for a quick look
    thumbs = [Image.open(pth).resize((W // 3, H // 3)) for pth in clean_paths]
    sheet = Image.new("RGB", (3 * (W // 3) + 40, 2 * (H // 3) + 30), "white")
    for i, t in enumerate(thumbs):
        sheet.paste(t, (10 + (i % 3) * (W // 3 + 10), 10 + (i // 3) * (H // 3 + 10)))
    sheet.save(out / "overview.png")
    return cases


if __name__ == "__main__":
    cs = build(Path(sys.argv[1]), Path(sys.argv[2]))
    print(len(cs), "cases")
