"""Stronger analyzer: two reading passes, the Adjust panel and known-label pairing."""
import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from ocr_service.api.app import create_app
from ocr_service.domain.models import BBox, ConfidenceTier, Page, Region, RegionSource
from ocr_service.forms.fields import extract_fields, match_label, parse_date
from ocr_service.preprocessing.auto_enhance import Adjustments, apply_adjustments
from ocr_service.preprocessing.ocr_passes import PRIMARY, is_weak, merge_passes, prepare, upscale_factor
from ocr_service.providers.easyocr_provider import EasyOcrProvider
from ocr_service.providers.registry import ProviderRegistry

from .conftest import png_bytes, text_page, wait_job
from .test_ocr import StubReader


def reg(i, text, x0, y0, x1, y1, conf=0.9):
    return Region(id=f"r{i}", page_index=0, bbox=BBox(x0=x0, y0=y0, x1=x1, y1=y1), text=text, confidence=conf,
                  source=RegionSource.PROVIDER, tier=ConfidenceTier.HIGH if conf >= 0.8 else ConfidenceTier.LOW)


# ---- reading passes ---------------------------------------------------------------
def test_is_weak_needs_a_share_of_low_confidence_lines():
    good = [reg(i, "x", 0, i / 10, 1, i / 10 + 0.05, 0.9) for i in range(7)]
    assert not is_weak(good + [reg(8, "y", 0, 0.9, 1, 0.95, 0.2)])
    assert is_weak(good[:2] + [reg(9, "y", 0, 0.9, 1, 0.95, 0.2)])
    assert is_weak([])


def test_merge_keeps_the_more_confident_reading_per_line():
    a = [reg(0, "মতা: রবিম", 0.1, 0.1, 0.5, 0.15, 0.31), reg(1, "Name: KARIM", 0.1, 0.2, 0.5, 0.25, 0.95)]
    b = [reg(10, "মাতা: রহিমা", 0.1, 0.1, 0.5, 0.15, 0.72), reg(11, "Name: KAR1M", 0.1, 0.2, 0.5, 0.25, 0.60),
         reg(12, "new line", 0.1, 0.4, 0.5, 0.45, 0.5), reg(13, "noise", 0.7, 0.7, 0.75, 0.72, 0.1),
         reg(14, "KARIM", 0.2, 0.2, 0.3, 0.25, 0.99)]  # a piece of an existing line: not repeated
    out = merge_passes(a, b)
    texts = [r.text for r in out]
    assert texts == ["মাতা: রহিমা", "Name: KARIM", "new line"]
    assert out[0].id == "r0"  # id of the line is kept so corrections still apply
    assert [c.text for c in out[0].candidates] == ["মতা: রবিম"]  # the other reading is kept for review
    assert [c.text for c in out[1].candidates] == ["Name: KAR1M"]


def test_prepare_upscales_small_pages_uniformly():
    img = np.full((400, 300, 3), 255, np.uint8)
    out = prepare(img, PRIMARY)
    f = upscale_factor(img.shape)
    assert out.shape[:2] == (round(400 * f), round(300 * f)) and f == pytest.approx(800 / 300)
    assert upscale_factor((3000, 2000, 3)) == 1.0


# ---- Adjust panel ----------------------------------------------------------------
def test_adjustments_are_clamped_and_bad_values_ignored():
    a = Adjustments.from_dict({"brightness": 500, "gamma": 0, "black_level": 200, "white_level": 100,
                               "hue": "abc", "threshold": "128", "grayscale": "true", "nope": 1})
    assert a.brightness == 100 and a.gamma == 0.2 and a.black_level == 200 and a.white_level == 201
    assert a.hue == 0 and a.threshold == 128 and a.grayscale is True
    assert Adjustments.from_dict(None).is_neutral() and Adjustments.from_dict("x").is_neutral()
    assert "brightness=100.0" in a.describe()


def test_apply_adjustments_levels_threshold_and_neutral():
    img = np.zeros((20, 20, 3), np.uint8)
    img[:, :10] = (90, 120, 150)
    img[:, 10:] = (200, 210, 220)
    assert np.array_equal(apply_adjustments(img, Adjustments()), img)
    bw = apply_adjustments(img, Adjustments.from_dict({"threshold": 160}))
    assert set(np.unique(bw)) == {0, 255} and bw[0, 0, 0] == 0 and bw[0, 15, 0] == 255
    lv = apply_adjustments(img, Adjustments.from_dict({"black_level": 100, "white_level": 200, "grayscale": True}))
    assert lv[0, 15].min() == 255 and 55 < lv[0, 0, 0] < 75  # grey 126 -> (126-100)*2.55
    grey = apply_adjustments(img, Adjustments.from_dict({"saturation": -100}))
    assert int(grey[0, 0].max()) - int(grey[0, 0].min()) <= 2


@pytest.fixture
def client(settings):
    r = ProviderRegistry()
    r.register(EasyOcrProvider(reader_factory=lambda *a: StubReader(items=[
        ([[100, 100], [600, 100], [600, 150], [100, 150]], "Loan Amount: 125000", 0.93)])))
    with TestClient(create_app(settings, registry=r)) as c:
        yield c


def _doc(c):
    r = c.post("/documents", files={"file": ("s.png", png_bytes(text_page()))}).json()
    wait_job(c, r["job_id"])
    return r["document_id"]


def test_enhanced_page_image_and_preview(client, settings):
    doc = _doc(client)
    res = client.get(f"/documents/{doc}/result").json()
    assert res["pages"][0]["enhancement"] and res["pages"][0]["enhanced_ref"]
    enh = client.get(f"/documents/{doc}/pages/0/image", params={"variant": "enhanced"})
    assert enh.status_code == 200 and enh.content[:4] == b"\x89PNG"
    before = sorted(p.name for p in (settings.data_dir / doc).rglob("*"))
    pv = client.post(f"/documents/{doc}/pages/0/preview", params={"max_side": 500}, json={"threshold": 128})
    assert pv.status_code == 200 and pv.content[:4] == b"\x89PNG"
    img = cv2.imdecode(np.frombuffer(pv.content, np.uint8), cv2.IMREAD_COLOR)
    assert max(img.shape[:2]) <= 500 and set(np.unique(img)) <= {0, 255}
    assert sorted(p.name for p in (settings.data_dir / doc).rglob("*")) == before  # nothing saved
    assert client.post(f"/documents/{doc}/pages/7/preview", json={}).status_code == 404


def test_reprocess_with_adjustments_records_them(client):
    doc = _doc(client)
    j = client.post(f"/documents/{doc}/reprocess", json={"adjustments": {"contrast": 20}}).json()
    wait_job(client, j["job_id"])
    res = client.get(f"/documents/{doc}/result").json()
    assert any("contrast" in s for s in res["pages"][0]["enhancement"])
    assert res["status"] == "completed"


# ---- label / value pairing ---------------------------------------------------------
@pytest.mark.parametrize("raw,key", [
    ("Date of Birtn", "date_of_birth"), ("Date ol Birth", "date_of_birth"), ("IDN0", "nid"), ("Narne", "name"),
    ("মাতা", "mother"), ("Father's Name", "father"), ("জন্ম তারিখ", "date_of_birth"),
])
def test_known_labels_tolerate_ocr_slips(raw, key):
    assert match_label(raw)[0] == key


def test_unrelated_words_are_not_labels():
    assert match_label("Government") is None and match_label("x") is None


def _id_card_page():
    return Page(index=0, width_px=1600, height_px=1000, regions=[
        reg(0, "National ID Card / জাতীয় পরিচয় পত্র", 0.3, 0.19, 0.8, 0.23),
        reg(1, "মাতা: রহিমা", 0.29, 0.6, 0.4, 0.645),
        reg(2, "বেগম", 0.43, 0.6, 0.48, 0.645, 0.5),  # wide word gap split the value
        reg(3, "Date ol Birtn: 05 Mar 1990", 0.29, 0.7, 0.6, 0.745),
        reg(4, "ID NO 1234567890", 0.29, 0.8, 0.55, 0.845),  # no colon
        reg(5, "পিতা", 0.29, 0.5, 0.33, 0.545), reg(6, "মোঃ আব্দুল মালেক", 0.36, 0.5, 0.55, 0.545),
    ])


def test_id_card_pairs_split_values_fuzzy_labels_and_no_colon():
    f = {x.key: x for x in extract_fields(_id_card_page())}
    assert f["mother"].label == "মাতা" and f["mother"].value == "রহিমা বেগম"
    assert any("joined from 2" in w for w in f["mother"].warnings)
    dob = f["date_of_birth"]
    assert dob.label == "Date of Birth" and dob.normalized_value == "1990-03-05" and dob.valid
    assert any("Label read as" in w for w in dob.warnings)
    assert f["nid"].value == "1234567890" and f["nid"].valid is True
    assert f["father"].value == "মোঃ আব্দুল মালেক"
    assert "nid" in f and sum(x.key == "nid" for x in extract_fields(_id_card_page())) == 1  # title is not an ID


def test_far_away_text_on_the_same_row_is_not_joined():
    page = Page(index=0, width_px=1600, height_px=1000, regions=[
        reg(0, "Name: KARIM", 0.05, 0.5, 0.2, 0.53), reg(1, "Photo", 0.9, 0.5, 0.97, 0.53)])
    assert {x.key: x.value for x in extract_fields(page)}["name"] == "KARIM"


@pytest.mark.parametrize("value,ok", [("1234567890", True), ("1990123456789", True), ("12345", False),
                                      ("12345678901234567", True)])
def test_nid_length_check(value, ok):
    page = Page(index=0, regions=[reg(0, f"NID No: {value}", 0.1, 0.1, 0.5, 0.13)])
    assert extract_fields(page)[0].valid is ok


@pytest.mark.parametrize("value,ok", [("01712345678", True), ("০১৭১২৩৪৫৬৭৮", True), ("0121234567", False)])
def test_mobile_check(value, ok):
    page = Page(index=0, regions=[reg(0, f"Mobile: {value}", 0.1, 0.1, 0.5, 0.13)])
    f = extract_fields(page)[0]
    assert f.key == "mobile" and f.valid is ok


@pytest.mark.parametrize("text,iso", [("05 Mar 1990", "1990-03-05"), ("5 March 1990", "1990-03-05"),
                                      ("০৫ মার্চ ১৯৯০", "1990-03-05"), ("31 Feb 1990", None)])
def test_month_name_dates(text, iso):
    assert parse_date(text)[0] == iso
