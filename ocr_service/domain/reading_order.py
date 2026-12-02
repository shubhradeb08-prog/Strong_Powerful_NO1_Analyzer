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


def order_boxes(boxes: Sequence[BBox], full_width: float = 0.6) -> list[int]:
    """Return indices of `boxes` in reading order."""
    items = list(enumerate(boxes))
    if not items:
        return []
    separators = sorted([t for t in items if t[1].width >= full_width], key=lambda t: t[1].y0)
    others = [t for t in items if t[1].width < full_width]

    result: list[int] = []
    prev_y = -1.0
    bands = separators + [(None, None)]
    for sep in bands:
        limit = sep[1].y0 if sep[1] is not None else 2.0
        band = [t for t in others if prev_y <= _center_y(t[1]) < limit]
        for col in _columns(band):
            result.extend(i for i, _ in col)
        if sep[0] is not None:
            result.append(sep[0])
            prev_y = _center_y(sep[1])
    # anything not captured (should not happen) appended deterministically
    missing = [i for i, _ in items if i not in set(result)]
    return result + sorted(missing, key=lambda i: (boxes[i].y0, boxes[i].x0))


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
