"""Form field extraction: label -> value pairs, checkboxes, number/date checks.

Works on any regions that already have text (native PDF text, DOCX tables,
OCR lines). Pairs are only created from text that is on the page:
- "Label: value" inside one line, or
- a label line ending in ":" followed by the nearest line to its right on
  the same row (or directly below when nothing is to the right).
Values are kept exactly as read; normalisation goes into normalized_value.
Country-specific rules (e.g. ID formats) are NOT applied: spec says only
after configuration.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from datetime import date
from typing import Optional

import cv2
import numpy as np

from ..domain.models import (
    BBox,
    ConfidenceTier,
    ExtractedField,
    FieldValueType,
    Page,
    Region,
    RegionSource,
    RegionType,
    UncertaintyKind,
)
from ..preprocessing.quality import to_gray

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_INLINE = re.compile(r"^\s*([^:：]{2,60}?)\s*[:：]\s*(.+?)\s*$")
_LABEL_ONLY = re.compile(r"^\s*([^:：]{2,60}?)\s*[:：]\s*$")
_NUMBER = re.compile(r"^[\s৳$€£¥₹Tk.]*([-+]?\d{1,3}(?:[,\s]?\d{2,3})*(?:\.\d+)?)\s*(?:/-|Tk\.?|টাকা)?\s*$", re.I)
_DATE = re.compile(r"^\s*(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})\s*$")
_DATE_LABEL = re.compile(r"(?i)date|dob|birth|তারিখ")
_NUMBER_LABEL = re.compile(r"(?i)amount|total|no\.?|number|phone|mobile|qty|price|টাকা|পরিমাণ|নম্বর|মোবাইল")


def to_ascii_digits(text: str) -> str:
    return text.translate(BN_DIGITS)


def parse_number(text: str) -> Optional[str]:
    t = to_ascii_digits(text).strip()
    m = _NUMBER.match(t)
    if not m:
        return None
    digits = re.sub(r"[^\d.\-+]", "", m.group(1))
    try:
        float(digits)
    except ValueError:
        return None
    return digits


_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_MONTHS.update({"জানুয়ারি": 1, "ফেব্রুয়ারি": 2, "মার্চ": 3, "এপ্রিল": 4, "মে": 5, "জুন": 6, "জুলাই": 7, "আগস্ট": 8,
                "সেপ্টেম্বর": 9, "অক্টোবর": 10, "নভেম্বর": 11, "ডিসেম্বর": 12})
_DATE_WORDS = re.compile(r"^\s*(\d{1,2})\s*[\s.,/-]\s*([^\s\d.,/-]+)\.?\s*[\s.,/-]\s*(\d{4})\s*$")


def parse_date(text: str) -> tuple[Optional[str], Optional[str]]:
    """Returns (iso_date, problem). Ambiguous day/month is reported, not guessed."""
    w = _DATE_WORDS.match(to_ascii_digits(text))
    if w:
        name = w.group(2).casefold()
        mo = _MONTHS.get(name) or _MONTHS.get(name[:3])
        if mo is None:
            return None, "not a recognised month name"
        try:
            return date(int(w.group(3)), mo, int(w.group(1))).isoformat(), None
        except ValueError:
            return None, "impossible date"
    m = _DATE.match(to_ascii_digits(text))
    if not m:
        return None, "not a recognised date format"
    a, b, c = (int(x) for x in m.groups())
    if a > 31:  # YYYY-MM-DD
        y, mo, d = a, b, c
    else:  # DD/MM/YYYY (the common format in Bangladesh); MM/DD is ambiguous when both <= 12
        d, mo, y = a, b, c
        if y < 100:
            return None, "two-digit year is ambiguous"
    try:
        iso = date(y, mo, d).isoformat()
    except ValueError:
        return None, "impossible date"
    problem = "day and month could be swapped" if a <= 12 and b <= 12 and a != b and a <= 31 and c > 31 else None
    return iso, problem


def _row_overlap(a: BBox, b: BBox) -> float:
    ov = max(0.0, min(a.y1, b.y1) - max(a.y0, b.y0))
    return ov / max(1e-6, min(a.height, b.height))


def _classify(label: str, value: str, f: ExtractedField, key: Optional[str] = None) -> None:
    kind = _VALUE_TYPES.get(key or "")
    if kind == "id":
        digits = re.sub(r"\D", "", to_ascii_digits(value))
        f.value_type = FieldValueType.NUMBER
        f.normalized_value = digits or None
        f.valid = len(digits) in (10, 13, 17) and len(digits) >= len(re.sub(r"\s", "", value)) - 1
        if not f.valid:
            f.warnings.append("A Bangladesh NID number has 10, 13 or 17 digits; check this value.")
        return
    if kind == "phone":
        digits = re.sub(r"\D", "", to_ascii_digits(value))
        f.value_type = FieldValueType.NUMBER
        f.normalized_value = digits or None
        f.valid = bool(re.fullmatch(r"(?:88)?01[3-9]\d{8}", digits))
        if not f.valid:
            f.warnings.append("A Bangladesh mobile number has 11 digits starting with 01; check this value.")
        return
    if kind in ("words", "text"):
        return  # checked elsewhere (amount in words) or free text: never forced into a number
    if kind == "percent":
        m = re.fullmatch(r"\s*(\d{1,2}(?:\.\d+)?)\s*(?:%|percent|শতাংশ)?\s*(?:p\.?a\.?)?\s*", to_ascii_digits(value), re.I)
        f.value_type = FieldValueType.NUMBER
        f.normalized_value = m.group(1) if m else None
        f.valid = m is not None and float(m.group(1)) <= 60
        if not f.valid:
            f.warnings.append("Expected an interest rate such as 9% or 9.5; check this value.")
        return
    if kind == "date" or _DATE_LABEL.search(label) or _DATE.match(to_ascii_digits(value)):
        f.value_type = FieldValueType.DATE
        iso, problem = parse_date(value)
        f.normalized_value = iso
        f.valid = iso is not None
        if problem:
            f.warnings.append(f"Date check: {problem}.")
        return
    num = parse_number(value)
    if num is not None or _NUMBER_LABEL.search(label):
        f.value_type = FieldValueType.NUMBER
        f.normalized_value = num
        f.valid = num is not None
        if num is None:
            f.warnings.append("Expected a number but the value does not parse as one.")
        elif to_ascii_digits(value) != value:
            f.warnings.append("Bengali digits converted to 0-9 in normalized_value.")


def _tier(*regions: Optional[Region]) -> ConfidenceTier:
    order = [ConfidenceTier.LOW, ConfidenceTier.UNKNOWN, ConfidenceTier.MEDIUM, ConfidenceTier.HIGH]
    tiers = [r.tier for r in regions if r is not None]
    return min(tiers, key=order.index) if tiers else ConfidenceTier.UNKNOWN


# Known labels (Bengali and English) on Bangladeshi IDs, bank and loan forms.
# key -> aliases. Matching ignores case, spaces and punctuation and tolerates
# small OCR slips ("Date of Birtn"); the label shown is the alias that matched.
KNOWN_LABELS: dict[str, list[str]] = {
    "name_bn": ["নাম"],
    "name": ["Name", "Full Name", "Applicant Name", "Customer Name", "Borrower Name", "গ্রাহকের নাম",
             "আবেদনকারীর নাম"],
    "father": ["পিতা", "Father", "Father's Name", "Fathers Name", "পিতার নাম"],
    "mother": ["মাতা", "Mother", "Mother's Name", "Mothers Name", "মাতার নাম"],
    "spouse": ["স্বামী", "স্ত্রী", "স্বামী/স্ত্রী", "Husband", "Wife", "Spouse", "Spouse Name", "স্বামীর নাম"],
    "date_of_birth": ["Date of Birth", "জন্ম তারিখ", "DOB", "Birth Date", "জন্মতারিখ"],
    "nid": ["ID NO", "NID No", "NID", "ID Number", "NID Number", "National ID No", "জাতীয় পরিচয়পত্র নম্বর",
            "এনআইডি নম্বর"],
    "address": ["Address", "ঠিকানা", "Present Address", "Permanent Address", "বর্তমান ঠিকানা", "স্থায়ী ঠিকানা"],
    "blood_group": ["Blood Group", "রক্তের গ্রুপ"],
    "mobile": ["Mobile", "Mobile No", "Phone", "Phone No", "মোবাইল", "মোবাইল নম্বর", "Contact No"],
    "account_no": ["Account No", "A/C No", "Account Number", "হিসাব নম্বর", "হিসাব নং"],
    "loan_amount": ["Loan Amount", "Amount", "Sanctioned Amount", "ঋণের পরিমাণ", "টাকার পরিমাণ"],
    "date": ["Date", "তারিখ", "Issue Date", "প্রদানের তারিখ"],
    "branch": ["Branch", "শাখা"],
    "occupation": ["Occupation", "পেশা"],
    "place_of_birth": ["Place of Birth", "জন্মস্থান"],
    "amount_in_words": ["In Words", "Amount in Words", "Taka in Words", "কথায়", "টাকা (কথায়)", "কথায় টাকা"],
    "installment": ["Installment", "Instalment", "Monthly Installment", "EMI", "কিস্তি", "মাসিক কিস্তি"],
    "interest_rate": ["Interest Rate", "Rate of Interest", "সুদের হার"],
    "tenure": ["Tenure", "Loan Period", "Loan Tenure", "মেয়াদ", "ঋণের মেয়াদ"],
    "loan_purpose": ["Purpose", "Purpose of Loan", "Loan Purpose", "ঋণের উদ্দেশ্য", "উদ্দেশ্য"],
    "guarantor": ["Guarantor", "Guarantor Name", "জামিনদার", "জামিনদারের নাম"],
    "monthly_income": ["Monthly Income", "মাসিক আয়"],
    # Land papers (khatian, mutation order, land tax receipt, deed) and other loan-file papers.
    # Exact aliases here also stop land labels such as "জমির পরিমাণ" being taken as a loan amount.
    "khatian_no": ["খতিয়ান নং", "খতিয়ান নম্বর", "Khatian No", "খঃ নং"],
    "old_khatian_no": ["পূর্বের খতিয়ান নং", "পুরাতন খতিয়ান নং", "Old Khatian No"],
    "new_khatian_no": ["নতুন খতিয়ান নং", "নামজারি খতিয়ান নং", "সৃজিত খতিয়ান নং", "New Khatian No"],
    "mouza": ["মৌজা", "মৌজার নাম", "Mouza"],
    "jl_no": ["জে.এল. নং", "জেএল নং", "জে.এল নং", "জে এল নং", "JL No", "J.L. No"],
    "district": ["জেলা", "District"],
    "upazila": ["উপজেলা", "থানা", "উপজেলা/থানা", "Upazila", "Thana"],
    "owner_name": ["মালিকের নাম", "মালিক", "Owner Name", "Owner's Name"],
    "share": ["অংশ", "Share"],
    "land_area": ["জমির পরিমাণ", "মোট জমি", "জমির মোট পরিমাণ", "Land Area", "Area of Land"],
    "dag_no": ["দাগ নং", "দাগ নম্বর", "Dag No", "Plot No"],
    "land_class": ["জমির শ্রেণি", "জমির শ্রেণী", "শ্রেণি", "শ্রেণী", "Land Class"],
    "mutation_case_no": ["মোকদ্দমা নং", "নামজারি মোকদ্দমা নং", "নামজারি কেস নং", "Mutation Case No"],
    "order_date": ["আদেশের তারিখ", "Order Date"],
    "transfer_basis": ["হস্তান্তরের সূত্র", "প্রাপ্তির সূত্র", "Basis of Transfer"],
    "receipt_no": ["রসিদ নং", "দাখিলা নং", "Receipt No"],
    "holding_no": ["হোল্ডিং নং", "Holding No"],
    "fiscal_year": ["অর্থবছর", "অর্থ বছর", "বাংলা সন", "Fiscal Year"],
    "payment_date": ["পরিশোধের তারিখ", "আদায়ের তারিখ", "Payment Date"],
    "deed_no": ["দলিল নং", "দলিল নম্বর", "Deed No"],
    "deed_date": ["দলিলের তারিখ", "রেজিস্ট্রির তারিখ", "Deed Date", "Registration Date"],
    "deed_seller": ["দাতার নাম", "দাতা", "বিক্রেতার নাম", "Seller", "Donor"],
    "deed_buyer": ["গ্রহীতার নাম", "গ্রহীতা", "ক্রেতার নাম", "Buyer", "Donee"],
    "sub_registry": ["সাব-রেজিস্ট্রি অফিস", "সাব রেজিস্ট্রি অফিস", "Sub-Registry Office"],
    "tin": ["ই-টিআইএন", "টিআইএন নং", "e-TIN", "TIN No", "TIN"],
    "trade_license_no": ["ট্রেড লাইসেন্স নং", "Trade License No", "Trade Licence No"],
    "ref_no": ["Ref", "Ref No", "Memo No", "স্মারক নং", "সূত্র নং"],
}
_VALUE_TYPES = {"date_of_birth": "date", "date": "date", "nid": "id", "mobile": "phone", "account_no": "number",
                "loan_amount": "number", "installment": "number", "monthly_income": "number",
                "interest_rate": "percent", "amount_in_words": "words", "tenure": "text", "loan_purpose": "text",
                "guarantor": "text", "name": "text", "name_bn": "text", "father": "text", "mother": "text",
                "spouse": "text", "address": "text", "occupation": "text", "branch": "text",
                "order_date": "date", "payment_date": "date", "deed_date": "date"}
_VALUE_TYPES.update({k: "text" for k in (
    "khatian_no", "old_khatian_no", "new_khatian_no", "mouza", "jl_no", "district", "upazila", "owner_name", "share",
    "land_area", "dag_no", "land_class", "mutation_case_no", "transfer_basis", "receipt_no", "holding_no",
    "fiscal_year", "deed_no", "deed_seller", "deed_buyer", "sub_registry", "tin", "trade_license_no", "ref_no")})


def _norm_label(s: str) -> str:
    s = unicodedata.normalize("NFC", s).casefold()
    return "".join(ch for ch in s if unicodedata.category(ch)[0] in "LMN")


# Letter shapes OCR engines commonly confuse in Latin text ("Narne", "IDN0").
# Bengali: য/ম and ম/স are often confused on worn ID cards ("যাতা" for মাতা).
_OCR_FOLD = [("rn", "m"), ("vv", "w"), ("0", "o"), ("q", "o"), ("1", "l"), ("|", "l"), ("য", "ম")]


def _fold(n: str) -> str:
    for a, b in _OCR_FOLD:
        n = n.replace(a, b)
    return n


_ALIASES = [(key, alias, _norm_label(alias)) for key, aliases in KNOWN_LABELS.items() for alias in aliases]


def match_label(text: str) -> Optional[tuple[str, str, float]]:
    """(key, alias, similarity) for a known label, else None."""
    n = _norm_label(text)
    if len(n) < 2:
        return None
    best = None
    for key, alias, an in _ALIASES:
        if n == an:
            return key, alias, 1.0
        if _fold(n) == _fold(an):
            return key, alias, 0.97
        if abs(len(n) - len(an)) > max(2, len(an) // 3):
            continue
        r = difflib.SequenceMatcher(None, n, an).ratio()
        need = 0.85 if len(an) <= 4 else 0.78
        if r >= need and (best is None or r > best[2]):
            best = (key, alias, r)
    return best


def _known_prefix(text: str) -> Optional[tuple[str, str, float, str]]:
    """A known label at the start of a line without a colon: (key, alias, score, rest)."""
    words = text.split()
    for k in (4, 3, 2, 1):
        if len(words) <= k:
            continue
        m = match_label(" ".join(words[:k]))
        if m and m[2] >= 0.85 and _plausible(m[0], " ".join(words[k:])):
            return m[0], m[1], m[2], " ".join(words[k:])
    return None


# land-record numbers: without a colon they need a digit after them, so a table header such as
# "দাগ নং জমির শ্রেণি পরিমাণ" is not read as a dag number
_NEEDS_DIGIT = {"dag_no", "khatian_no", "old_khatian_no", "new_khatian_no", "jl_no", "mutation_case_no",
                "receipt_no", "holding_no", "deed_no", "share"}


def _plausible(key: str, value: str) -> bool:
    """Without a colon, an ID/phone/number/date label must be followed by digits ("National ID Card" is a title)."""
    if _VALUE_TYPES.get(key) in ("id", "phone", "number", "date") or key in _NEEDS_DIGIT:
        return bool(re.search(r"\d", to_ascii_digits(value)))
    return True


_SEP = re.compile(r"^\s*([^:：;]{1,60}?)\s*[:：;]\s*(.*?)\s*$")


def _clean_value(v: str) -> str:
    return " ".join(v.strip().lstrip(":：;.-").split())


def extract_fields(page: Page) -> list[ExtractedField]:
    lines = [r for r in page.regions if r.text and r.text != "[UNREADABLE]"
             and r.type not in (RegionType.TABLE, RegionType.CHECKBOX)]
    fields: list[ExtractedField] = []
    used: set[str] = set()
    W = float(page.width_px or 1000)
    H = float(page.height_px or 1000)

    def add(label: str, value: Optional[str], lr: Region, vrs: list[Region], key: Optional[str] = None,
            read_as: Optional[str] = None) -> None:
        regs = [lr] + [v for v in vrs if v is not lr]
        bs = [r.bbox for r in regs if r.bbox is not None]
        bbox = BBox(x0=min(b.x0 for b in bs), y0=min(b.y0 for b in bs),
                    x1=max(b.x1 for b in bs), y1=max(b.y1 for b in bs)) if bs else None
        value = _clean_value(value) if value else None
        vr = vrs[0] if vrs else None
        f = ExtractedField(id=f"p{page.index}-f{len(fields):03d}", page_index=page.index, label=label.strip(),
                           key=key, value=value or None, label_region_id=lr.id,
                           value_region_id=(vr or lr).id if value else None, bbox=bbox, tier=_tier(*regs))
        if read_as and _norm_label(read_as) != _norm_label(label):
            f.warnings.append(f'Label read as "{read_as.strip()}"; matched to the known label "{label}".')
        if value:
            _classify(label, value, f, key)
        else:
            f.warnings.append("Label found but no value next to it.")
        if any(r.uncertainty != UncertaintyKind.NONE for r in regs):
            f.warnings.append("Source text is uncertain; review before use.")
        if len(vrs) > 1:
            f.warnings.append(f"Value joined from {len(vrs)} pieces on the same line.")
        fields.append(f)

    # 1. rows: lines that share a baseline, left to right
    rows: list[list[Region]] = []
    for r in sorted((r for r in lines if r.bbox is not None), key=lambda r: (r.bbox.y0 + r.bbox.y1) / 2):
        for row in rows:
            if _row_overlap(row[0].bbox, r.bbox) > 0.5:
                row.append(r)
                break
        else:
            rows.append([r])
    pending_label_only: list[tuple[Region, str, Optional[tuple]]] = []

    for row in rows:
        row.sort(key=lambda r: r.bbox.x0)
        cur = None  # [label, key, read_as, label_region, value_texts, value_regions, last_region]
        done: list[list] = []
        for frag in row:
            text = frag.text or ""
            m = _SEP.match(text) if (":" in text or "：" in text or ";" in text) else None
            known = match_label(m.group(1)) if m else None
            if m and (":" in text or "：" in text or known):
                if cur:
                    done.append(cur)
                label_txt, value_txt = m.group(1), m.group(2)
                label, key = (known[1], known[0]) if known else (label_txt, None)
                cur = [label, key, label_txt, frag, [value_txt] if value_txt else [], [frag] if value_txt else [], frag]
                continue
            whole = match_label(text) if ":" not in text else None
            if whole and whole[2] >= 0.9 and (cur is None or whole[0] != cur[1]):
                if cur:  # a label on its own ("পিতা"), its value is the next piece on the row
                    done.append(cur)
                cur = [whole[1], whole[0], text, frag, [], [], frag]
                continue
            kp = _known_prefix(text)
            if kp and (cur is None or kp[0] != cur[1]):
                if cur:
                    done.append(cur)
                cur = [kp[1], kp[0], " ".join(text.split()[: len(text.split()) - len(kp[3].split())]), frag,
                       [kp[3]], [frag], frag]
                continue
            if cur is not None:
                h_px = max(cur[6].bbox.height, frag.bbox.height) * H
                gap_px = (frag.bbox.x0 - cur[6].bbox.x1) * W
                if gap_px <= 8 * h_px:
                    cur[4].append(text)
                    cur[5].append(frag)
                    cur[6] = frag
                    continue
            if cur:
                done.append(cur)
                cur = None
        if cur:
            done.append(cur)
        for label, key, read_as, lr, vtexts, vregs, _ in done:
            used.add(lr.id)
            used.update(v.id for v in vregs)
            if vtexts:
                add(label, " ".join(vtexts), lr, vregs, key, read_as)
            else:
                pending_label_only.append((lr, label, (key, read_as)))

    # 2. a label with nothing to its right: take the line directly below
    for lr, label, (key, read_as) in pending_label_only:
        below = [c for c in lines if c.id not in used and c.bbox is not None
                 and 0 <= c.bbox.y0 - lr.bbox.y1 < 2.5 * lr.bbox.height
                 and abs(c.bbox.x0 - lr.bbox.x0) < 0.1 and not _SEP.match(c.text or "")]
        cand = min(below, key=lambda c: c.bbox.y0) if below else None
        if cand is not None:
            used.add(cand.id)
        add(label, cand.text if cand else None, lr, [cand] if cand else [], key, read_as)

    # DOCX / native tables with two columns: treat as label | value rows
    for r in page.regions:
        if r.type == RegionType.TABLE and r.table and r.table.n_cols == 2:
            for row in r.table.cells:
                if row[0] and row[1] and not row[0].strip().isdigit():
                    f = ExtractedField(id=f"p{page.index}-f{len(fields):03d}", page_index=page.index,
                                       label=row[0].strip().rstrip(":："), value=row[1], label_region_id=r.id,
                                       value_region_id=r.id, bbox=r.bbox, tier=r.tier)
                    _classify(f.label, row[1], f)
                    fields.append(f)
    return fields


# ---- checkboxes ---------------------------------------------------------------
def _has_four_straight_sides(bw: np.ndarray, x: int, y: int, w: int, h: int, min_cover: float = 0.85) -> bool:
    """Each edge of the box (a 3px strip) must be inked along most of its length, corners included."""
    t = max(2, min(w, h) // 8)
    strips = [bw[y:y + t, x:x + w], bw[y + h - t:y + h, x:x + w], bw[y:y + h, x:x + t], bw[y:y + h, x + w - t:x + w]]
    for i, s in enumerate(strips):
        if s.size == 0:
            return False
        line = (s > 0).any(axis=0 if i < 2 else 1)  # per column (top/bottom) or per row (left/right)
        if line.mean() < min_cover:
            return False
    # Square corners: round letters (o, O, a, e, 0) leave the corner pixels empty.
    c = max(2, min(w, h) // 6)
    corners = [bw[y:y + c, x:x + c], bw[y:y + c, x + w - c:x + w],
               bw[y + h - c:y + h, x:x + c], bw[y + h - c:y + h, x + w - c:x + w]]
    for k in corners:
        if k.size == 0 or (k > 0).mean() < 0.35:
            return False
    return True


def detect_checkboxes(img: np.ndarray, page_index: int, min_side_frac: float = 0.008,
                      max_side_frac: float = 0.04) -> list[Region]:
    """Find small square outlines and decide checked/unchecked from interior ink.

    Output text is "[x]" / "[ ]", or None when the fill is ambiguous.
    """
    gray = to_gray(img)
    h, w = gray.shape
    short = min(h, w)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)  # outer shapes only: letter holes are not boxes
    boxes: list[tuple[int, int, int, int]] = []
    for c in contours:
        x, y, cw, ch = cv2.boundingRect(c)
        if not (min_side_frac * short <= cw <= max_side_frac * short):
            continue
        if not (0.8 <= cw / max(ch, 1) <= 1.25):
            continue
        approx = cv2.approxPolyDP(c, 0.08 * cv2.arcLength(c, True), True)
        if len(approx) != 4 or cv2.contourArea(c) < 0.6 * cw * ch:
            continue
        if not _has_four_straight_sides(bw, x, y, cw, ch):
            continue  # letters like O, D, 0 are not boxes
        if any(abs(x - bx) < 4 and abs(y - by) < 4 for bx, by, _, _ in boxes):
            continue  # inner/outer edge of the same box
        boxes.append((x, y, cw, ch))
    out: list[Region] = []
    for x, y, cw, ch in boxes:
        m = max(2, int(0.2 * cw))
        inner = bw[y + m:y + ch - m, x + m:x + cw - m]
        if inner.size == 0:
            continue
        fill = float((inner > 0).mean())
        if fill >= 0.18:
            text, tier = "[x]", ConfidenceTier.HIGH if fill > 0.3 else ConfidenceTier.MEDIUM
        elif fill <= 0.04:
            text, tier = "[ ]", ConfidenceTier.HIGH if fill < 0.015 else ConfidenceTier.MEDIUM
        else:
            text, tier = None, ConfidenceTier.LOW
        out.append(Region(
            id=f"p{page_index}-cb{len(out):03d}", page_index=page_index, type=RegionType.CHECKBOX,
            type_confidence=ConfidenceTier.MEDIUM, bbox=BBox.from_pixels(x, y, x + cw, y + ch, w, h),
            text=text, confidence=None, tier=tier,
            uncertainty=UncertaintyKind.NONE if text else UncertaintyKind.VISUALLY_UNREADABLE,
            source=RegionSource.LOCAL_LAYOUT, provider_id="opencv_checkbox", block_kind="checkbox",
            warnings=[] if text else [f"Checkbox fill is ambiguous ({fill:.0%} ink); check by eye."],
        ))
    return out


def label_checkboxes(page: Page, checkboxes: list[Region]) -> list[ExtractedField]:
    """Attach each checkbox to the nearest text line on its right in the same row."""
    lines = [r for r in page.regions if r.text and r.bbox is not None and r.type != RegionType.CHECKBOX]
    out: list[ExtractedField] = []
    for cb in checkboxes:
        # a box sits beside text of about its own height; a speck under a number is not a checkbox for it
        right = [l for l in lines if l.bbox.x0 >= cb.bbox.x1 - 0.005 and l.bbox.x0 - cb.bbox.x1 < 0.1
                 and _row_overlap(cb.bbox, l.bbox) > 0.4 and 0.4 <= cb.bbox.height / max(1e-6, l.bbox.height) <= 2.5
                 and not re.fullmatch(r"[\d\s.,/:-]+", to_ascii_digits(l.text or ""))]
        label = min(right, key=lambda l: l.bbox.x0) if right else None
        f = ExtractedField(
            id=f"p{page.index}-cbf{len(out):03d}", page_index=page.index,
            label=(label.text.strip() if label else "(unlabelled checkbox)"), value=cb.text,
            value_type=FieldValueType.CHECKBOX,
            normalized_value={"[x]": "checked", "[ ]": "unchecked"}.get(cb.text or ""),
            valid=cb.text is not None, label_region_id=label.id if label else None, value_region_id=cb.id,
            bbox=cb.bbox, tier=_tier(cb, label), warnings=list(cb.warnings),
        )
        out.append(f)
    return out
