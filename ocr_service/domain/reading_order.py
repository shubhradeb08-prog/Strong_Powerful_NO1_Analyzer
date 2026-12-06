"""Reading-order assignment that does not merge unrelated columns.

Algorithm (recursive XY-cut, simplified):
1. Full-width blocks (spanning more than `full_width` of the page) act as
   separators: content above them is read before content below.
2. Between separators, blocks are grouped into columns by horizontal
   overlap. Columns are read left to right, each top to bottom.
"""
from __future__ import annotations

from typing import Sequence

from .models import BBox, Region


def _overlap_1d(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _columns(boxes: list[tuple[int, BBox]]) -> list[list[tuple[int, BBox]]]:
    cols: list[list[tuple[int, BBox]]] = []
    spans: list[list[float]] = []
    for item in sorted(boxes, key=lambda t: t[1].x0):
        _, b = item
        placed = False
        for ci, span in enumerate(spans):
            ov = _overlap_1d(b.x0, b.x1, span[0], span[1])
            if ov > 0.3 * min(b.width, span[1] - span[0]) and ov > 0:
                cols[ci].append(item)
                span[0] = min(span[0], b.x0)
                span[1] = max(span[1], b.x1)
                placed = True
                break
        if not placed:
            cols.append([item])
            spans.append([b.x0, b.x1])
    order = sorted(range(len(cols)), key=lambda i: spans[i][0])
    return [sorted(cols[i], key=lambda t: (t[1].y0, t[1].x0)) for i in order]


def _spans_multiple_columns(b: BBox, spans: list[tuple[float, float]]) -> bool:
    hits = sum(1 for s0, s1 in spans if _overlap_1d(b.x0, b.x1, s0, s1) > 0.15 * (s1 - s0))
    return hits >= 2


def order_boxes(boxes: Sequence[BBox], full_width: float = 0.6, background_area: float = 0.5) -> list[int]:
    """Return indices of `boxes` in reading order.

    - Background-sized boxes (e.g. a full-page scan image) come first and do
      not take part in ordering.
    - Separators are wide, short blocks (titles, footers, full-width
      paragraphs) or blocks that straddle two or more columns.
    """
    items = list(enumerate(boxes))
    if not items:
        return []
    background = [i for i, b in items if b.area >= background_area]
    rest = [(i, b) for i, b in items if b.area < background_area]

    def is_wide(b: BBox) -> bool:
        return b.width >= full_width and b.height <= 0.15

    narrow = [t for t in rest if not is_wide(t[1])]
    spans = [(min(b.x0 for _, b in col), max(b.x1 for _, b in col)) for col in _columns(narrow)]
    seps = [t for t in rest if is_wide(t[1]) or (len(spans) >= 2 and _spans_multiple_columns(t[1], spans))]
    sep_ids = {i for i, _ in seps}
    others = [t for t in rest if t[0] not in sep_ids]
    seps.sort(key=lambda t: _center_y(t[1]))

    result: list[int] = list(background)
    prev = -1.0
    for sep in seps + [None]:
        limit = _center_y(sep[1]) if sep is not None else 2.0
        band = [t for t in others if prev <= _center_y(t[1]) < limit]
        for col in _columns(band):
            result.extend(i for i, _ in col)
        if sep is not None:
            result.append(sep[0])
            prev = limit
    return result


def _center_y(b: BBox) -> float:
    return (b.y0 + b.y1) / 2


def assign_reading_order(regions: list[Region]) -> list[Region]:
    """Set reading_order per page and return regions sorted by page then order."""
    by_page: dict[int, list[Region]] = {}
    for r in regions:
        by_page.setdefault(r.page_index, []).append(r)
    out: list[Region] = []
    for page in sorted(by_page):
        rs = by_page[page]
        if any(r.bbox is None for r in rs):
            # No geometry (e.g. DOCX): keep the document's own order.
            for n, r in enumerate(rs):
                r.reading_order = n
            out.extend(rs)
            continue
        idx = order_boxes([r.bbox for r in rs])
        for n, i in enumerate(idx):
            rs[i].reading_order = n
        out.extend(sorted(rs, key=lambda r: r.reading_order))
    return out
