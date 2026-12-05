"""Weak or split lines are read again from several edited copies; the agreed reading wins."""
import numpy as np

from ocr_service.domain.models import BBox, ConfidenceTier, Page, Region, RegionSource, RegionType
from ocr_service.forms.fields import extract_fields, label_checkboxes
from ocr_service.preprocessing.line_reread import clean_edges, group_lines, is_latin, line_variants, reread_lines, rover


def reg(i, text, x0, y0, x1, y1, conf=0.9):
    return Region(id=f"r{i}", page_index=0, bbox=BBox(x0=x0, y0=y0, x1=x1, y1=y1), text=text, confidence=conf,
                  source=RegionSource.PROVIDER, tier=ConfidenceTier.HIGH if conf >= 0.85 else ConfidenceTier.LOW,
                  provider_id="easyocr_local")


def test_group_lines_joins_close_pieces_only():
    regs = [reg(0, "Date of Birtn:", 0.31, 0.735, 0.50, 0.785), reg(1, "11", 0.53, 0.74, 0.57, 0.785),
            reg(2, "Sep", 0.57, 0.73, 0.65, 0.79), reg(3, "1983", 0.64, 0.74, 0.72, 0.785),
            reg(4, "Photo", 0.05, 0.74, 0.12, 0.78)]  # far left: its own line
    lines = group_lines(regs, 1000, 1000)
    assert [[r.text for r in ln] for ln in lines] == [["Photo"], ["Date of Birtn:", "11", "Sep", "1983"]]


def test_clean_edges_and_script():
    assert clean_edges("~Name NOOH AHMAD ") == "Name NOOH AHMAD"
    assert clean_edges("` পিতা: মোঃ") == "পিতা: মোঃ"
    assert clean_edges("Amount (Taka)") == "Amount (Taka)"
    assert is_latin("ID NO: 2373144712") and not is_latin("নাম: নূহ আহমদ")


def test_rover_votes_word_by_word():
    readings = [("পিতা মোঃ আব্দুর রাজ্জক", 0.5), ("পিতা মোঃ আব্দুর রাজ্জাক", 0.6), ("পিতা মেঃ আব্দুর রাজ্জাক", 0.5),
                ("`পিতা মোঃ সাবব", 0.2)]
    r = rover(readings, ("পিতা মোঃ সব্্যু রাজ্জাক", 0.4))
    assert r.text == "পিতা মোঃ আব্দুর রাজ্জাক"
    assert 0.5 < r.confidence < 1
    agreed = rover([("ID NO: 2373144712", 0.8)] * 6, ("ID NO: 2373144712", 0.8))
    assert agreed.confidence > 0.85  # every edit reads it the same way
    assert rover([("", 0.0)], ("", 0.0)) is None


def test_variants_are_same_size_grey():
    crop = np.full((40, 200), 200, np.uint8)
    crop[15:25, 20:180] = 40
    vs = line_variants(crop)
    assert set(vs) == {"as_is", "noise_removed", "local_contrast", "levels", "sharpened", "darker"}
    assert all(v.shape == crop.shape and v.dtype == np.uint8 for v in vs.values())


def test_reread_replaces_weak_split_line_and_keeps_the_old_reading():
    img = np.full((1000, 1000, 3), 230, np.uint8)
    regs = [reg(0, "Date of Birtn:", 0.31, 0.735, 0.50, 0.785, 0.6), reg(1, "11 Sep 1983", 0.53, 0.74, 0.72, 0.785, 0.9),
            reg(2, "Clear line", 0.1, 0.1, 0.3, 0.13, 0.99)]
    calls = []

    def read(crop, latin):
        calls.append(latin)
        return "Date of Birth: 11 Sep 1983", 0.8

    out, improved = reread_lines(regs, img, read, latin_reader=True)
    assert improved == 1 and len(calls) == 6 and all(calls)
    merged = next(r for r in out if r.text.startswith("Date"))
    assert merged.text == "Date of Birth: 11 Sep 1983" and merged.variant_id == "line_reread_latin"
    assert merged.bbox.x0 == 0.31 and abs(merged.bbox.x1 - 0.72) < 1e-6
    assert [c.text for c in merged.candidates][0] == "Date of Birtn: 11 Sep 1983"
    assert any("edited copies" in w for w in merged.warnings)
    assert any(r.text == "Clear line" and r.id == "r2" for r in out)  # confident single line untouched


def test_reread_keeps_the_page_reading_when_edits_disagree():
    img = np.full((1000, 1000, 3), 230, np.uint8)
    regs = [reg(0, "মাতা: নুর জাহান", 0.3, 0.6, 0.5, 0.65, 0.7)]
    answers = iter([("মতা", 0.1), ("ডাহান", 0.1), ("x", 0.05), ("মতাঃব ডা", 0.1), ("y", 0.1), ("z", 0.1)])
    out, improved = reread_lines(regs, img, lambda c, l: next(answers), latin_reader=True)
    assert improved == 0 and out[0].text == "মাতা: নুর জাহান" and out[0].id == "r0"


def test_checkbox_speck_under_a_number_is_not_a_field_value():
    page = Page(index=0, width_px=1300, height_px=830, regions=[
        reg(0, "ID NO:", 0.31, 0.816, 0.44, 0.87), reg(1, "2373144712", 0.46, 0.81, 0.69, 0.87)])
    speck = Region(id="cb", page_index=0, type=RegionType.CHECKBOX, bbox=BBox(x0=0.428, y0=0.864, x1=0.434, y1=0.872),
                   text="[x]", source=RegionSource.LOCAL_LAYOUT, tier=ConfidenceTier.MEDIUM)
    page.regions.append(speck)
    f = {x.key: x for x in extract_fields(page)}
    assert f["nid"].value == "2373144712" and f["nid"].valid is True
    assert label_checkboxes(page, [speck])[0].label == "(unlabelled checkbox)"
