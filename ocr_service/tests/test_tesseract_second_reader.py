"""Tesseract adds its readings of a weak Bengali line to the vote; it never reads Latin lines or the page,
and a failure of it never stops the page."""
import numpy as np

from ocr_service.domain.models import BBox, ConfidenceTier, Region, RegionSource
from ocr_service.preprocessing.line_reread import SECOND_VARIANTS, reread_lines
from ocr_service.providers import tesseract_lines


def reg(text, conf, y=0.6):
    return Region(id="r0", page_index=0, bbox=BBox(x0=0.3, y0=y, x1=0.5, y1=y + 0.05), text=text, confidence=conf,
                  source=RegionSource.PROVIDER, tier=ConfidenceTier.LOW, provider_id="easyocr_local")


def test_second_reader_votes_on_bengali_lines():
    img = np.full((1000, 1000, 3), 230, np.uint8)
    # The page reader is unsure and its edited copies disagree; the second reader agrees on one reading.
    first = iter([("মতা ডাহান", 0.3), ("মাতা: নূর জাহান", 0.4), ("x", 0.1), ("মতাঃব", 0.1), ("y", 0.1), ("z", 0.1)])
    seen = []

    def second(crop, latin):
        seen.append((crop.shape, latin))
        return "মাতা: নূর জাহান", 0.7

    out, improved = reread_lines([reg("মতাঃব ডাহান", 0.3)], img, lambda c, l: next(first), latin_reader=True,
                                 second_reader=second)
    assert improved == 1 and out[0].text == "মাতা: নূর জাহান"
    assert len(seen) == len(SECOND_VARIANTS) and not any(latin for _, latin in seen)


def test_second_reader_skips_latin_lines_and_its_errors_are_ignored():
    img = np.full((1000, 1000, 3), 230, np.uint8)
    called = []
    reread_lines([reg("Date of Birtn: 11 Sep 1983", 0.5)], img, lambda c, l: ("Date of Birth: 11 Sep 1983", 0.8),
                 latin_reader=True, second_reader=lambda c, l: called.append(1) or ("", 0.0))
    assert not called

    def broken(crop, latin):
        raise RuntimeError("tesseract crashed")

    out, _ = reread_lines([reg("মাতা: নুর জাহান", 0.5)], img, lambda c, l: ("মাতা: নুর জাহান", 0.8),
                          latin_reader=True, second_reader=broken)
    assert out[0].text == "মাতা: নুর জাহান"


def test_switched_off_by_setting(monkeypatch):
    monkeypatch.setenv("ANALYZER_TESSERACT_VOTE", "0")
    tesseract_lines.available.cache_clear()
    try:
        assert tesseract_lines.available() is False
    finally:
        tesseract_lines.available.cache_clear()


def test_not_available_without_bengali_model(monkeypatch, tmp_path):
    monkeypatch.setenv("ANALYZER_TESSDATA", str(tmp_path))  # empty folder
    monkeypatch.setattr(tesseract_lines, "_bundled", lambda: tmp_path / "none")
    monkeypatch.setattr(tesseract_lines.Path, "exists", lambda self: False)
    tesseract_lines.tessdata_dir.cache_clear()
    tesseract_lines.available.cache_clear()
    try:
        assert tesseract_lines.tessdata_dir() is None
        assert tesseract_lines.available() is False
    finally:
        tesseract_lines.tessdata_dir.cache_clear()
        tesseract_lines.available.cache_clear()
