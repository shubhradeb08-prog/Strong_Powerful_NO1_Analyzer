"""PDF handling with PyMuPDF: structure checks, rendering, and text layer.

Text from a PDF's own text layer is reported with source NATIVE_PDF_TEXT.
It is the document's embedded text, not OCR, and not handwriting.
"""
from __future__ import annotations

from dataclasses import dataclass

import pymupdf as fitz
import numpy as np

from ..domain.models import (
    BBox,
    ConfidenceTier,
    Region,
    RegionSource,
    RegionType,
    UncertaintyKind,
)


class PdfError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class PdfInfo:
    page_count: int
    encrypted: bool
    metadata: dict
    repaired: bool


def open_pdf(data: bytes, max_pages: int) -> tuple[fitz.Document, PdfInfo]:
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as e:
        raise PdfError("corrupt_file", "The PDF could not be opened; it may be damaged or truncated.") from e
    if doc.needs_pass:
        doc.close()
        raise PdfError("password_protected", "The PDF is password-protected. Remove the password and try again.")
    if doc.page_count == 0:
        doc.close()
        raise PdfError("corrupt_file", "The PDF has no pages.")
    if doc.page_count > max_pages:
        n = doc.page_count
        doc.close()
        raise PdfError("too_many_pages", f"The PDF has {n} pages; the limit is {max_pages}.")
    meta = {k: v for k, v in (doc.metadata or {}).items() if k in ("format", "producer", "creator") and v}
    return doc, PdfInfo(doc.page_count, bool(doc.is_encrypted), meta, bool(getattr(doc, "is_repaired", False)))


def render_page(page: fitz.Page, dpi: int, max_pixels: int) -> np.ndarray:
    rect = page.rect
    zoom = dpi / 72.0
    w, h = rect.width * zoom, rect.height * zoom
    if w * h > max_pixels:
        zoom *= (max_pixels / (w * h)) ** 0.5
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False, colorspace=fitz.csRGB)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    return arr[:, :, ::-1].copy()  # RGB -> BGR


def text_regions(page: fitz.Page, page_index: int, id_prefix: str) -> list[Region]:
    """Native text blocks (and image blocks) with normalised coordinates."""
    rect = page.rect
    W, H = rect.width, rect.height
    data = page.get_text("dict", sort=False)
    regions: list[Region] = []
    font_sizes: dict[str, float] = {}
    for block in data.get("blocks", []):
        x0, y0, x1, y1 = block["bbox"]
        try:
            bbox = BBox.from_pixels(x0 - rect.x0, y0 - rect.y0, x1 - rect.x0, y1 - rect.y0, W, H)
        except ValueError:
            continue
        rid = f"{id_prefix}-n{len(regions):04d}"
        if block.get("type") == 1:  # image block
            regions.append(
                Region(id=rid, page_index=page_index, type=RegionType.IMAGE, type_confidence=ConfidenceTier.HIGH,
                       bbox=bbox, source=RegionSource.NATIVE_PDF_TEXT, block_kind="image",
                       uncertainty=UncertaintyKind.NOT_RECOGNISED,
                       warnings=["Embedded image: any text inside it needs OCR."])
            )
            continue
        lines, sizes = [], []
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            lines.append("".join(s.get("text", "") for s in spans))
            sizes.extend(s.get("size", 0) for s in spans)
        text = "\n".join(lines).strip()
        if not text:
            continue
        regions.append(
            Region(
                id=rid, page_index=page_index, type=RegionType.PRINTED_TEXT, type_confidence=ConfidenceTier.HIGH,
                bbox=bbox, text=text, confidence=1.0, tier=ConfidenceTier.HIGH,
                uncertainty=UncertaintyKind.NONE, source=RegionSource.NATIVE_PDF_TEXT,
                provider_id="pymupdf", model=f"PyMuPDF {fitz.VersionBind}",
                block_kind="text", warnings=[],
            )
        )
        font_sizes[rid] = max(sizes) if sizes else 0.0
    _mark_headings(regions, font_sizes)
    return regions


def _mark_headings(regions: list[Region], font_sizes: dict[str, float]) -> None:
    if not font_sizes:
        return
    body = float(np.median(list(font_sizes.values())))
    for r in regions:
        fs = font_sizes.get(r.id)
        if fs is None:
            continue
        r.block_kind = "heading" if fs >= body * 1.25 and len(r.text or "") < 200 else "paragraph"


def has_meaningful_text(regions: list[Region], min_chars: int = 20) -> bool:
    return sum(len(r.text or "") for r in regions if r.source == RegionSource.NATIVE_PDF_TEXT) >= min_chars
