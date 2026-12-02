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

import re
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
_NUMBER = re.compile(r"^[\s৳$€£¥₹Tk.]*[-+]?\d{1,3}(?:[,\s]?\d{2,3})*(?:\.\d+)?\s*(?:/-|Tk\.?|টাকা)?\s*$", re.I)
_DATE = re.compile(r"^\s*(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})\s*$")
_DATE_LABEL = re.compile(r"(?i)date|dob|birth|তারিখ")
_NUMBER_LABEL = re.compile(r"(?i)amount|total|no\.?|number|phone|mobile|qty|price|টাকা|পরিমাণ|নম্বর|মোবাইল")


def to_ascii_digits(text: str) -> str:
    return text.translate(BN_DIGITS)


def parse_number(text: str) -> Optional[str]:
    t = to_ascii_digits(text).strip()
    if not _NUMBER.match(t):
        return None
    digits = re.sub(r"[^\d.\-+]", "", t)
    try:
        float(digits)
    except ValueError:
        return None
    return digits


def parse_date(text: str) -> tuple[Optional[str], Optional[str]]:
    """Returns (iso_date, problem). Ambiguous day/month is reported, not guessed."""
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


def _classify(label: str, value: str, f: ExtractedField) -> None:
    if _DATE_LABEL.search(label) or _DATE.match(to_ascii_digits(value)):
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


def extract_fields(page: Page) -> list[ExtractedField]:
    lines = [r for r in page.regions if r.text and r.text != "[UNREADABLE]" and r.type != RegionType.TABLE]
    fields: list[ExtractedField] = []
    used: set[str] = set()

    def add(label: str, value: Optional[str], lr: Region, vr: Optional[Region]) -> None:
        bbox = None
        if lr.bbox is not None:
            bs = [lr.bbox] + ([vr.bbox] if vr is not None and vr.bbox is not None else [])
            bbox = BBox(x0=min(b.x0 for b in bs), y0=min(b.y0 for b in bs),
                        x1=max(b.x1 for b in bs), y1=max(b.y1 for b in bs))
        f = ExtractedField(id=f"p{page.index}-f{len(fields):03d}", page_index=page.index, label=label.strip(),
                           value=value, label_region_id=lr.id, value_region_id=(vr or lr).id if value else None,
                           bbox=bbox, tier=_tier(lr, vr))
        if value:
            _classify(label, value, f)
        else:
            f.warnings.append("Label found but no value next to it.")
        if any(r is not None and r.uncertainty != UncertaintyKind.NONE for r in (lr, vr)):
            f.warnings.append("Source text is uncertain; review before use.")
        fields.append(f)

    for r in lines:
        if r.id in used:
            continue
        for line in (r.text or "").splitlines():
            m = _INLINE.match(line)
            if m and not _LABEL_ONLY.match(line):
                add(m.group(1), m.group(2), r, None)
                used.add(r.id)
    for r in lines:
        if r.id in used or r.bbox is None:
            continue
        m = _LABEL_ONLY.match(r.text or "")
        if not m:
            continue
        right = [c for c in lines if c.id not in used and c.id != r.id and c.bbox is not None
                 and c.bbox.x0 >= r.bbox.x1 - 0.01 and _row_overlap(r.bbox, c.bbox) > 0.5]
        below = [c for c in lines if c.id not in used and c.id != r.id and c.bbox is not None
                 and 0 <= c.bbox.y0 - r.bbox.y1 < 2.5 * r.bbox.height
                 and abs(c.bbox.x0 - r.bbox.x0) < 0.1]
        cand = min(right, key=lambda c: c.bbox.x0) if right else (min(below, key=lambda c: c.bbox.y0) if below else None)
        used.add(r.id)
        if cand is not None:
            used.add(cand.id)
        add(m.group(1), cand.text if cand else None, r, cand)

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
        right = [l for l in lines if l.bbox.x0 >= cb.bbox.x1 - 0.005 and l.bbox.x0 - cb.bbox.x1 < 0.1
                 and _row_overlap(cb.bbox, l.bbox) > 0.4]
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
