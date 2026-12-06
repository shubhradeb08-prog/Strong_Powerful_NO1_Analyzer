"""DOCX extraction with python-docx.

Reads body paragraphs and tables in document order, plus headers and
footers. Text comes from the file structure (source DOCX), not OCR.
DOCX has no page geometry, so regions have bbox=None and page_index=0.
Embedded pictures are counted and reported; text inside them needs OCR.
"""
from __future__ import annotations

import io

import docx
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from ..text.bijoy import bijoy_to_unicode, is_bijoy_font
from ..domain.models import (
    ConfidenceTier,
    Issue,
    Region,
    RegionSource,
    RegionType,
    Severity,
    TableData,
    UncertaintyKind,
)


class DocxError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _iter_block_items(d: DocxDocument):
    body = d.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, d)
        elif child.tag == qn("w:tbl"):
            yield Table(child, d)


def _region(rid: str, text: str | None, kind: str, rtype: RegionType = RegionType.PRINTED_TEXT, **kw) -> Region:
    return Region(
        id=rid, page_index=0, type=rtype, type_confidence=ConfidenceTier.HIGH, bbox=None,
        text=text, confidence=1.0, tier=ConfidenceTier.HIGH, uncertainty=UncertaintyKind.NONE,
        source=RegionSource.DOCX, provider_id="python-docx", block_kind=kind, **kw,
    )


def _run_font(run, para_font: str | None, default_font: str | None) -> str | None:
    name = run.font.name
    if name is None:
        rpr = run._element.rPr
        fonts = rpr.rFonts if rpr is not None else None
        if fonts is not None:
            name = fonts.get(qn("w:ascii")) or fonts.get(qn("w:hAnsi"))
    if name is None and run.style is not None and run.style.font is not None:
        name = run.style.font.name
    return name or para_font or default_font


def _para_text(p: Paragraph, default_font: str | None, stats: dict) -> str:
    """Paragraph text, with runs in a SutonnyMJ/Bijoy font converted to Unicode Bengali."""
    para_font = p.style.font.name if p.style is not None and p.style.font is not None else None
    parts: list[tuple[bool, str]] = []
    for run in p.runs:
        mj = is_bijoy_font(_run_font(run, para_font, default_font))
        if parts and parts[-1][0] == mj:
            parts[-1] = (mj, parts[-1][1] + run.text)
        else:
            parts.append((mj, run.text))
    if not any(mj for mj, _ in parts):
        return p.text
    stats["bijoy_runs"] = stats.get("bijoy_runs", 0) + sum(1 for mj, t in parts if mj and t.strip())
    return "".join(bijoy_to_unicode(t) if mj else t for mj, t in parts)


def extract_docx(data: bytes, id_prefix: str) -> tuple[list[Region], list[Issue], dict]:
    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:
        raise DocxError("corrupt_file", "The Word document could not be opened.") from e

    regions: list[Region] = []
    issues: list[Issue] = []
    stats: dict = {}
    try:
        default_font = d.styles["Normal"].font.name
    except KeyError:
        default_font = None

    def nid() -> str:
        return f"{id_prefix}-d{len(regions):04d}"

    for sec_i, section in enumerate(d.sections):
        for kind, part in (("header", section.header), ("footer", section.footer)):
            try:
                if part.is_linked_to_previous and sec_i > 0:
                    continue
                text = "\n".join(_para_text(p, default_font, stats) for p in part.paragraphs).strip()
            except Exception:
                text = ""
            if text:
                regions.append(_region(nid(), text, kind))

    for block in _iter_block_items(d):
        if isinstance(block, Paragraph):
            text = _para_text(block, default_font, stats).strip()
            if not text:
                continue
            style = (block.style.name if block.style is not None else "") or ""
            kind = "heading" if style.lower().startswith(("heading", "title")) else "paragraph"
            regions.append(_region(nid(), text, kind))
        else:
            rows: list[list[str | None]] = []
            for row in block.rows:
                rows.append([("\n".join(_para_text(p, default_font, stats) for p in c.paragraphs).strip() or None)
                             for c in row.cells])
            n_cols = max((len(r) for r in rows), default=0)
            flat = "\n".join("\t".join(c or "" for c in r) for r in rows)
            regions.append(
                _region(nid(), flat, "table", RegionType.TABLE,
                        table=TableData(n_rows=len(rows), n_cols=n_cols, cells=rows))
            )

    n_images = len(d.inline_shapes)
    if n_images:
        issues.append(Issue(code="embedded_images", severity=Severity.INFO,
                            message=f"{n_images} embedded picture(s); text inside pictures is not extracted without OCR.",
                            page_index=0, details={"count": n_images}))
    if stats.get("bijoy_runs"):
        issues.append(Issue(code="bijoy_converted", severity=Severity.INFO,
                            message="Text typed in SutonnyMJ (Bijoy) was converted to Unicode Bengali so it can be "
                                    "read, searched and copied. The original file is unchanged.",
                            page_index=0, details={"runs": stats["bijoy_runs"]}))
    meta = {"sections": len(d.sections), "embedded_images": n_images, "bijoy_runs": stats.get("bijoy_runs", 0)}
    return regions, issues, meta
