"""DOCX and searchable-PDF exports.

Both keep uncertainty visible:
- DOCX: low/unknown-confidence text is highlighted yellow, unreadable or
  unrecognised regions are written as explicit markers, and fields are listed
  with their checks.
- Searchable PDF: the page image (or the original PDF page) is kept as is and
  an invisible text layer is placed at each region's exact position. Regions
  with no text add nothing; markers are never made searchable as if read.
"""
from __future__ import annotations

import io
import os
import re
from pathlib import Path
from typing import Optional

import docx
import pymupdf as fitz
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from ..domain.models import UNREADABLE, ConfidenceTier, DocumentResult, RegionSource, RegionType
from ..storage import Storage
from ..text.bijoy import DEFAULT_BIJOY_FONT, unicode_to_bijoy
from .basic import NOT_RECOGNISED_MARK


def _ordered(page):
    return sorted(page.regions, key=lambda r: (r.reading_order is None, r.reading_order or 0))


# ---- DOCX ------------------------------------------------------------------
_BN_SPAN = re.compile(r"[\u0980-\u09FF\u200c\u200d]+(?:[ \u0964]+[\u0980-\u09FF\u200c\u200d]+)*")


def _set_font(run, name: str) -> None:
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.get_or_add_rFonts()
    for attr in ("w:ascii", "w:hAnsi", "w:cs"):
        fonts.set(qn(attr), name)


def _add(p, text: str, mj: bool) -> list:
    """Add text to a paragraph. With mj, Bengali goes in SutonnyMJ as Bijoy codes and everything
    else stays in a normal font (SutonnyMJ would draw English letters as Bengali signs)."""
    if not mj or not _BN_SPAN.search(text):
        return [p.add_run(text)]
    runs, pos = [], 0
    for m in _BN_SPAN.finditer(text):
        if m.start() > pos:
            r = p.add_run(text[pos:m.start()])
            _set_font(r, "Times New Roman")
            runs.append(r)
        r = p.add_run(unicode_to_bijoy(m.group(0)))
        _set_font(r, DEFAULT_BIJOY_FONT)
        runs.append(r)
        pos = m.end()
    if pos < len(text):
        r = p.add_run(text[pos:])
        _set_font(r, "Times New Roman")
        runs.append(r)
    return runs


def _cell(cell, text: str, mj: bool) -> None:
    if not mj:
        cell.text = text
        return
    cell.text = ""
    _add(cell.paragraphs[0], text, True)


def to_docx(result: DocumentResult, bengali_font: str = "unicode") -> bytes:
    """bengali_font: "unicode" (Nirmala UI / Nikosh / Kalpurush) or "sutonnymj" (Bijoy codes in SutonnyMJ)."""
    mj = bengali_font.lower() in ("sutonnymj", "bijoy", "sutonny")
    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name = "Nirmala UI"  # Windows font with Bengali glyphs; Word substitutes if missing
    style.font.size = Pt(11)
    d.add_heading(f"Extracted text: {result.filename}", level=1)
    meta = d.add_paragraph()
    meta.add_run(f"Pages: {result.page_count}   Engines: {', '.join(result.providers_used) or 'document text layer'}   "
                 f"Uploaded to cloud: {'yes' if result.uploaded_to_cloud else 'no'}"
                 + ("   Bengali in SutonnyMJ (Bijoy)" if mj else "")).italic = True
    legend = d.add_paragraph()
    r = legend.add_run("Yellow highlight = low or unknown confidence, check against the original. ")
    r.font.highlight_color = WD_COLOR_INDEX.YELLOW
    legend.add_run(f"{NOT_RECOGNISED_MARK} and {UNREADABLE} mark text that was not read.")

    for page in result.pages:
        d.add_heading(f"Page {page.index + 1}", level=2)
        for reg in _ordered(page):
            if reg.type == RegionType.IMAGE and reg.text is None:
                continue
            if reg.type == RegionType.TABLE and reg.table:
                t = d.add_table(rows=reg.table.n_rows, cols=reg.table.n_cols)
                t.style = "Table Grid"
                for i, row in enumerate(reg.table.cells):
                    for j, val in enumerate(row[: reg.table.n_cols]):
                        _cell(t.cell(i, j), val or "", mj)
                continue
            if reg.text is None:
                if reg.source == RegionSource.LOCAL_LAYOUT and reg.type != RegionType.CHECKBOX:
                    p = d.add_paragraph()
                    run = p.add_run(NOT_RECOGNISED_MARK)
                    run.font.color.rgb = RGBColor(0x99, 0x33, 0x33)
                continue
            if reg.block_kind == "heading":
                if mj:
                    _add(d.add_heading("", level=3), reg.text, True)
                else:
                    d.add_heading(reg.text, level=3)
                continue
            p = d.add_paragraph()
            for run in _add(p, reg.text, mj):
                if reg.text == UNREADABLE:
                    run.font.color.rgb = RGBColor(0x99, 0x33, 0x33)
                elif reg.tier in (ConfidenceTier.LOW, ConfidenceTier.UNKNOWN) and not reg.human_verified:
                    run.font.highlight_color = WD_COLOR_INDEX.YELLOW

    if result.fields:
        d.add_heading("Form fields", level=2)
        t = d.add_table(rows=1, cols=5)
        t.style = "Table Grid"
        for c, h in zip(t.rows[0].cells, ("Page", "Label", "Value", "Check", "Confidence")):
            c.text = h
        for f in result.fields:
            row = t.add_row().cells
            row[0].text = str(f.page_index + 1)
            _cell(row[1], f.label, mj)
            _cell(row[2], f.display_value if f.value is not None else "(none)", mj)
            row[3].text = {True: "ok", False: "FAILED", None: ""}[f.valid] + (
                f" ({'; '.join(f.warnings)})" if f.warnings else "")
            row[4].text = f.tier.value
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# ---- searchable PDF ------------------------------------------------------------
FONT_CANDIDATES = [
    os.environ.get("SEARCHABLE_PDF_FONT", ""),
    r"C:\Windows\Fonts\Nirmala.ttf",  # Windows 10/11, includes Bengali
    r"C:\Windows\Fonts\Vrinda.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
]


def _find_font() -> Optional[str]:
    for c in FONT_CANDIDATES:
        if c and Path(c).is_file():
            return c
    return None


class ExportError(Exception):
    pass


def to_searchable_pdf(result: DocumentResult, storage: Storage) -> tuple[bytes, list[str]]:
    """Returns (pdf_bytes, warnings)."""
    if result.media_type.endswith("wordprocessingml.document"):
        raise ExportError("Word documents are already text; export DOCX or TXT instead.")
    warnings: list[str] = []
    font_path = _find_font()
    font = fitz.Font(fontfile=font_path) if font_path else fitz.Font("helv")
    if not font_path:
        warnings.append("No Bengali-capable font found; non-Latin text may not be searchable. "
                        "Set SEARCHABLE_PDF_FONT to a .ttf file.")
    src_pdf = None
    if result.media_type == "application/pdf":
        src_pdf = fitz.open(storage.resolve_ref(result.original_ref))
    out = fitz.open()
    missing_glyphs = 0
    try:
        for page in result.pages:
            if src_pdf is not None and page.has_text_layer:
                out.insert_pdf(src_pdf, from_page=page.index, to_page=page.index)  # already searchable
                continue
            if not page.rendered_ref:
                warnings.append(f"Page {page.index + 1} has no rendered image and was skipped.")
                continue
            img_path = storage.resolve_ref(page.rendered_ref)
            if page.width_pt and page.height_pt:
                pw, ph = page.width_pt, page.height_pt
            else:  # image input: 1 px = 0.75 pt (96 dpi) keeps text sizes sensible
                pw, ph = (page.width_px or 1000) * 0.75, (page.height_px or 1400) * 0.75
            pg = out.new_page(width=pw, height=ph)
            pg.insert_image(pg.rect, filename=str(img_path))
            tw = fitz.TextWriter(pg.rect)
            for reg in _ordered(page):
                if not reg.text or reg.text in (UNREADABLE,) or reg.bbox is None or reg.type == RegionType.CHECKBOX:
                    continue
                text = " ".join(reg.text.split())
                if any(not font.has_glyph(ord(ch)) for ch in text if not ch.isspace()):
                    missing_glyphs += 1
                rect = fitz.Rect(reg.bbox.x0 * pw, reg.bbox.y0 * ph, reg.bbox.x1 * pw, reg.bbox.y1 * ph)
                size = max(1.0, rect.height * 0.8)
                width = font.text_length(text, fontsize=size)
                if width > rect.width and width > 0:
                    size = max(1.0, size * rect.width / width)
                tw.append((rect.x0, rect.y1 - rect.height * 0.2), text, font=font, fontsize=size)
            tw.write_text(pg, render_mode=3)  # 3 = invisible text
        if missing_glyphs:
            warnings.append(f"{missing_glyphs} region(s) contain characters the font cannot encode; "
                            "those may not be searchable.")
        data = out.tobytes(garbage=3, deflate=True)
    finally:
        out.close()
        if src_pdf is not None:
            src_pdf.close()
    return data, warnings
