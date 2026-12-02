"""TXT, JSON and CSV exports. DOCX and searchable-PDF exports come in Stage 6.

Exports never fill gaps: a region with no recognised text is written as an
explicit marker, so readers can see where text is missing.
"""
from __future__ import annotations

import csv
import io

from ..domain.models import DocumentResult, RegionSource

NOT_RECOGNISED_MARK = "[NOT RECOGNISED]"


def to_json(result: DocumentResult) -> str:
    return result.model_dump_json(indent=2)


def to_txt(result: DocumentResult) -> str:
    out: list[str] = []
    for page in result.pages:
        out.append(f"===== Page {page.index + 1} =====")
        regions = sorted(page.regions, key=lambda r: (r.reading_order is None, r.reading_order or 0))
        for r in regions:
            if r.text is None:
                if r.source == RegionSource.LOCAL_LAYOUT:
                    out.append(NOT_RECOGNISED_MARK)
                continue
            out.append(r.text)
        out.append("")
    return "\n".join(out).rstrip() + "\n"


CSV_COLUMNS = [
    "page", "reading_order", "region_id", "type", "block_kind", "source", "provider_id", "variant_id",
    "confidence", "tier", "uncertainty", "review_rank", "x0", "y0", "x1", "y1", "text",
]


def to_csv(result: DocumentResult) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_COLUMNS)
    for page in result.pages:
        for r in sorted(page.regions, key=lambda r: (r.reading_order is None, r.reading_order or 0)):
            b = r.bbox
            w.writerow([
                page.index + 1, r.reading_order, r.id, r.type.value, r.block_kind or "", r.source.value,
                r.provider_id or "", r.variant_id or "",
                "" if r.confidence is None else f"{r.confidence:.4f}", r.tier.value, r.uncertainty.value,
                r.review_rank if r.review_rank is not None else "",
                *(("", "", "", "") if b is None else (f"{b.x0:.5f}", f"{b.y0:.5f}", f"{b.x1:.5f}", f"{b.y1:.5f}")),
                _csv_safe(r.text if r.text is not None else NOT_RECOGNISED_MARK),
            ])
    return buf.getvalue()


def _csv_safe(text: str) -> str:
    """Neutralise spreadsheet formula injection."""
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text
