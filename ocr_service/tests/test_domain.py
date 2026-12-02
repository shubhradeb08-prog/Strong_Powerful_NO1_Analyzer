import pytest
from pydantic import ValidationError

from ocr_service.domain.confidence import mark_unreadable, rank_for_review, tier_for
from ocr_service.domain.models import (
    UNREADABLE, BBox, ConfidenceTier, Region, RegionSource, RegionType, UncertaintyKind,
)
from ocr_service.domain.reading_order import assign_reading_order, order_boxes


def R(i, bbox, **kw):
    return Region(id=f"r{i}", page_index=0, bbox=bbox, source=RegionSource.PROVIDER, **kw)


def test_bbox_rejects_invalid_coordinates():
    with pytest.raises(ValidationError):
        BBox(x0=-0.1, y0=0, x1=0.5, y1=0.5)
    with pytest.raises(ValidationError):
        BBox(x0=0.6, y0=0, x1=0.5, y1=0.5)
    b = BBox.from_pixels(-5, 10, 2000, 50, 1000, 100)  # clamped
    assert (b.x0, b.x1) == (0.0, 1.0)


def test_confidence_must_be_in_range():
    with pytest.raises(ValidationError):
        R(0, BBox(x0=0, y0=0, x1=1, y1=1), confidence=1.5)


def test_tiers():
    assert tier_for(None) == ConfidenceTier.UNKNOWN
    assert tier_for(0.95) == ConfidenceTier.HIGH
    assert tier_for(0.8) == ConfidenceTier.MEDIUM
    assert tier_for(0.2) == ConfidenceTier.LOW


def test_reading_order_two_columns_not_merged():
    title = BBox(x0=0.1, y0=0.02, x1=0.9, y1=0.06)
    l1 = BBox(x0=0.05, y0=0.10, x1=0.45, y1=0.20)
    r1 = BBox(x0=0.55, y0=0.10, x1=0.95, y1=0.20)
    l2 = BBox(x0=0.05, y0=0.22, x1=0.45, y1=0.40)
    r2 = BBox(x0=0.55, y0=0.25, x1=0.95, y1=0.40)
    footer = BBox(x0=0.1, y0=0.95, x1=0.9, y1=0.98)
    boxes = [r2, footer, l1, title, r1, l2]
    order = order_boxes(boxes)
    assert [boxes[i] for i in order] == [title, l1, l2, r1, r2, footer]


def test_reading_order_without_geometry_keeps_document_order():
    rs = [Region(id=f"d{i}", page_index=0, source=RegionSource.DOCX, text=str(i)) for i in range(3)]
    out = assign_reading_order(rs)
    assert [r.reading_order for r in out] == [0, 1, 2]


def test_review_ranking_puts_unreadable_and_handwriting_first():
    b = BBox(x0=0, y0=0, x1=0.1, y1=0.1)
    good = R(1, b, text="ok", confidence=0.99, tier=ConfidenceTier.HIGH, uncertainty=UncertaintyKind.NONE)
    hw = R(2, b, text="maybe", confidence=0.8, tier=ConfidenceTier.MEDIUM, type=RegionType.HANDWRITING,
           uncertainty=UncertaintyKind.LOW_ENGINE_CONFIDENCE)
    unread = mark_unreadable(R(3, b, type=RegionType.HANDWRITING), "too blurry")
    odd = R(4, b, text="Xq7#", confidence=0.97, tier=ConfidenceTier.HIGH,
            uncertainty=UncertaintyKind.SEMANTICALLY_UNUSUAL)
    ranked = rank_for_review([good, odd, hw, unread])
    assert ranked[0] is unread and unread.text == UNREADABLE
    assert ranked[1] is hw
    assert ranked[-1] is good
    assert [r.review_rank for r in ranked] == [1, 2, 3, 4]
    # 'confident but unusual' stays distinct from 'visually unreadable'
    assert odd.uncertainty != unread.uncertainty


def test_reading_order_scan_with_background_image_and_line_boxes():
    """Regression: a full-page scan image region and line-level OCR boxes
    (coordinates from a real EasyOCR run on a synthetic two-column page)."""
    bg = BBox(x0=0, y0=0, x1=1, y1=1)
    title = BBox(x0=0.077, y0=0.047, x1=0.607, y1=0.073)
    left = [BBox(x0=0.064, y0=0.11 + 0.04 * i, x1=0.26, y1=0.127 + 0.04 * i) for i in range(18)]
    right = [BBox(x0=0.561, y0=0.11 + 0.04 * i, x1=0.776, y1=0.13 + 0.04 * i) for i in range(18)]
    boxes = right[::-1] + [bg] + left[5:] + [title] + left[:5]
    order = [boxes[i] for i in order_boxes(boxes)]
    assert order == [bg, title] + left + right


def test_reading_order_single_column_lines():
    lines = [BBox(x0=0.08, y0=0.1 + 0.05 * i, x1=0.7, y1=0.13 + 0.05 * i) for i in range(10)]
    shuffled = lines[::2] + lines[1::2]
    assert [shuffled[i] for i in order_boxes(shuffled)] == lines
