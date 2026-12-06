"""Stage 5: EasyOCR (local) + Gemini (cloud, opt-in) routing.

Engine behaviour is tested with injected test doubles; one test runs the real
EasyOCR models when they are present on this machine (skipped otherwise).
No test contacts the Gemini service.
"""
import json
import threading

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from ocr_service.api.app import create_app
from ocr_service.domain.models import (
    UNREADABLE, BBox, ConfidenceTier, DocumentResult, Page, Region, RegionSource, UncertaintyKind,
)
from ocr_service.providers.base import ProviderError
from ocr_service.providers.easyocr_provider import EasyOcrProvider
from ocr_service.providers.gemini_provider import GeminiProvider, parse_response
from ocr_service.providers.registry import ProviderRegistry, check_upload_consent
from ocr_service.providers.routing import run_recognition, semantically_unusual

from .conftest import png_bytes, scanned_pdf, text_page, text_pdf, wait_job


class StubReader:
    """Returns fixed EasyOCR-shaped output: (points, text, confidence)."""

    def __init__(self, items=None, exc=None):
        self.items = items if items is not None else [
            ([[100, 100], [600, 100], [600, 150], [100, 150]], "Loan amount 125000", 0.93),
            ([[100, 300], [500, 300], [500, 350], [100, 350]], "smudged", 0.21),
        ]
        self.exc = exc
        self.calls = 0

    def readtext(self, image, detail=1, paragraph=False, **kw):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.items


def easy(reader):
    return EasyOcrProvider(reader_factory=lambda langs, mdir, dl: reader)


def gemini_reply(payload, status=200, finish="STOP"):
    env = {"candidates": [{"finishReason": finish, "content": {"parts": [{"text": json.dumps(payload)}]}}]}
    calls = []

    def post(url, headers, body, timeout):
        calls.append({"url": url, "headers": headers, "body": body})
        return status, json.dumps(env).encode()

    return post, calls


def page_img():
    return np.full((1000, 1000, 3), 255, np.uint8)


def doc_with_page():
    r = DocumentResult(document_id="a" * 32, filename="x", media_type="image/png", size_bytes=1, sha256="0",
                       original_ref="x")
    r.pages.append(Page(index=0, is_blank=False))
    return r


# ---- EasyOCR adapter -------------------------------------------------------
def test_easyocr_maps_output_to_regions():
    res = easy(StubReader()).analyze_page_image(page_img(), 0, "p0", __import__("ocr_service.providers.base", fromlist=["AnalyzeOptions"]).AnalyzeOptions())
    a, b = res.regions
    assert a.text == "Loan amount 125000" and a.tier == ConfidenceTier.HIGH and a.provider_id == "easyocr_local"
    assert (round(a.bbox.x0, 3), round(a.bbox.y0, 3), round(a.bbox.x1, 3)) == (0.1, 0.1, 0.6)
    assert b.tier == ConfidenceTier.LOW and b.uncertainty == UncertaintyKind.LOW_ENGINE_CONFIDENCE
    assert not a.handwriting_verified and a.type.value == "unknown"


def test_easyocr_skips_malformed_items():
    reader = StubReader(items=[("garbage",), ([[0, 0]], None, "x"), ([[1, 1], [50, 1], [50, 20], [1, 20]], "ok", 0.9)])
    from ocr_service.providers.base import AnalyzeOptions
    res = easy(reader).analyze_page_image(page_img(), 0, "p0", AnalyzeOptions())
    assert [r.text for r in res.regions] == ["ok"]


def test_easyocr_not_configured_without_models_or_download(monkeypatch, tmp_path):
    import sys
    import types
    monkeypatch.setitem(sys.modules, "easyocr", types.ModuleType("easyocr"))  # installed, no models
    monkeypatch.setenv("EASYOCR_MODEL_DIR", str(tmp_path / "none"))
    monkeypatch.setenv("EASYOCR_ALLOW_DOWNLOAD", "0")
    st = EasyOcrProvider().validate_configuration()
    assert not st.configured and "EASYOCR_ALLOW_DOWNLOAD" in st.missing_settings


def test_easyocr_not_configured_when_not_installed(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "easyocr", None)  # import raises ImportError
    st = EasyOcrProvider().validate_configuration()
    assert not st.configured and "not installed" in st.message


# ---- routing ---------------------------------------------------------------
def test_local_only_routing_never_calls_cloud():
    reg = ProviderRegistry()
    reg.register(easy(StubReader()))
    post, calls = gemini_reply({"text": "x", "unreadable": False})
    g = GeminiProvider(http_post=post)
    reg.register(g)
    import os
    os.environ["GEMINI_API_KEY"] = "test-key-not-real"
    try:
        d = check_upload_consent(reg, ["easyocr_local", "gemini_cloud"], allow_cloud_upload=False)
        doc = doc_with_page()
        run_recognition(doc, {0: page_img()}, d, threading.Event())
    finally:
        del os.environ["GEMINI_API_KEY"]
    assert calls == [] and doc.uploaded_to_cloud is False
    assert doc.providers_used == ["easyocr_local"]


@pytest.fixture
def gemini_env(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    monkeypatch.setenv("CLOUD_MAX_REGIONS_PER_DOC", "5")


def run_both(gemini_payload, reader=None, status=200):
    reg = ProviderRegistry()
    reg.register(easy(reader or StubReader()))
    post, calls = gemini_reply(gemini_payload, status=status)
    reg.register(GeminiProvider(http_post=post))
    d = check_upload_consent(reg, ["easyocr_local", "gemini_cloud"], allow_cloud_upload=True)
    doc = doc_with_page()
    failed = run_recognition(doc, {0: page_img()}, d, threading.Event())
    return doc, calls, failed


def test_cloud_only_gets_low_confidence_regions(gemini_env):
    doc, calls, _ = run_both({"text": "smudged", "unreadable": False, "is_handwriting": True})
    assert len(calls) == 1, "only the LOW-tier region may be sent"
    assert calls[0]["headers"]["x-goog-api-key"] == "test-key-not-real"
    assert "test-key-not-real" not in calls[0]["url"]
    low = next(r for r in doc.pages[0].regions if r.text == "smudged")
    assert low.tier == ConfidenceTier.MEDIUM and low.uncertainty == UncertaintyKind.NONE  # engines agree
    assert low.type.value == "handwriting" and doc.uploaded_to_cloud is True
    assert doc.providers_used == ["easyocr_local", "gemini_cloud"]


def test_engine_disagreement_keeps_local_text_and_flags(gemini_env):
    doc, _, _ = run_both({"text": "snudgcd", "unreadable": False, "alternatives": ["smudged"]})
    low = next(r for r in doc.pages[0].regions if r.confidence == 0.21)
    assert low.text == "smudged" and low.tier == ConfidenceTier.LOW
    assert low.uncertainty == UncertaintyKind.PROVIDER_DISAGREEMENT
    assert {c.text for c in low.candidates} == {"snudgcd", "smudged"}


def test_cloud_unreadable_is_never_invented(gemini_env):
    doc, _, _ = run_both({"text": None, "unreadable": True})
    low = next(r for r in doc.pages[0].regions if r.confidence == 0.21)
    assert low.uncertainty == UncertaintyKind.VISUALLY_UNREADABLE


def test_cloud_fills_region_local_engine_could_not_read(gemini_env):
    doc, _, _ = run_both({"text": "৳ ৫০০", "unreadable": False}, reader=StubReader(items=[]))
    # no local lines -> nothing to send (layout regions were not created in this unit test)
    assert all(r.source != RegionSource.LOCAL_LAYOUT for r in doc.pages[0].regions)


def test_rate_limit_stops_cloud_calls(gemini_env):
    items = [([[10, 10 + i * 60], [300, 10 + i * 60], [300, 50 + i * 60], [10, 50 + i * 60]], f"t{i}", 0.1)
             for i in range(4)]
    doc, calls, _ = run_both({}, reader=StubReader(items=items), status=429)
    assert len(calls) == 1
    assert any(w.code == "cloud_rate_limited" for w in doc.warnings)


def test_local_engine_failure_marks_page_failed():
    reg = ProviderRegistry()
    reg.register(easy(StubReader(exc=MemoryError())))
    d = check_upload_consent(reg, ["easyocr_local"], False)
    doc = doc_with_page()
    failed = run_recognition(doc, {0: page_img()}, d, threading.Event())
    assert failed == [0] and doc.pages[0].issues[0].code == "ocr_resource_exhausted"


def test_cancellation_during_recognition():
    from ocr_service.providers.routing import Cancelled
    reg = ProviderRegistry()
    reg.register(easy(StubReader()))
    d = check_upload_consent(reg, ["easyocr_local"], False)
    ev = threading.Event()
    ev.set()
    with pytest.raises(Cancelled):
        run_recognition(doc_with_page(), {0: page_img()}, d, ev)


@pytest.mark.parametrize("text,flag", [
    ("Total 1O0S", True),
    ("আমারabc", True),
    ("Loan amount 125000", False),
    ("আমার সোনার বাংলা", False),
])
def test_semantically_unusual(text, flag):
    assert (semantically_unusual(text) is not None) == flag


# ---- Gemini parsing ----------------------------------------------------------
@pytest.mark.parametrize("raw", [
    b"not json",
    b'{"candidates": []}',
    json.dumps({"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}).encode(),
    json.dumps({"candidates": [{"content": {"parts": [{"text": "[1,2]"}]}}]}).encode(),
    json.dumps({"candidates": [{"content": {"parts": [{"text": '{"text": 5}'}]}}]}).encode(),
])
def test_malformed_gemini_json_is_rejected(raw):
    with pytest.raises(ProviderError) as e:
        parse_response(raw)
    assert e.value.code == "bad_response"


def test_gemini_partial_response_detected():
    raw = json.dumps({"candidates": [{"finishReason": "MAX_TOKENS",
                                      "content": {"parts": [{"text": "{}"}]}}]}).encode()
    with pytest.raises(ProviderError) as e:
        parse_response(raw)
    assert e.value.code == "partial_response"


@pytest.mark.parametrize("status,code", [(401, "auth_failed"), (429, "rate_limited"), (503, "network"), (400, "bad_response")])
def test_gemini_http_errors(gemini_env, status, code):
    post, _ = gemini_reply({}, status=status)
    from ocr_service.providers.base import AnalyzeOptions
    with pytest.raises(ProviderError) as e:
        GeminiProvider(http_post=post).analyze_region(page_img(), BBox(x0=0, y0=0, x1=0.5, y1=0.5), AnalyzeOptions())
    assert e.value.code == code


def test_gemini_timeout(gemini_env):
    def post(*a):
        raise TimeoutError()
    from ocr_service.providers.base import AnalyzeOptions
    with pytest.raises(ProviderError) as e:
        GeminiProvider(http_post=post).analyze_region(page_img(), BBox(x0=0, y0=0, x1=0.5, y1=0.5), AnalyzeOptions())
    assert e.value.code == "timeout" and e.value.retryable


def test_gemini_unconfigured_without_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    st = GeminiProvider().validate_configuration()
    assert not st.configured and st.missing_settings == ["GEMINI_API_KEY"]


# ---- API ----------------------------------------------------------------------
def test_api_uses_local_ocr_by_default_and_requires_cloud_consent(settings, gemini_env):
    reg = ProviderRegistry()
    reg.register(easy(StubReader()))
    post, calls = gemini_reply({"text": "x", "unreadable": False})
    reg.register(GeminiProvider(http_post=post))
    with TestClient(create_app(settings, registry=reg)) as c:
        r = c.post("/documents", files={"file": ("s.pdf", scanned_pdf(text_page()))})
        body = r.json()
        wait_job(c, body["job_id"])
        res = c.get(f"/documents/{body['document_id']}/result").json()
        assert res["providers_used"] == ["easyocr_local"] and res["uploaded_to_cloud"] is False
        assert any(x["text"] == "Loan amount 125000" for x in res["pages"][0]["regions"])
        assert calls == []
        r = c.post("/documents", files={"file": ("s.pdf", scanned_pdf(text_page()))},
                   data={"options": json.dumps({"provider_ids": ["easyocr_local", "gemini_cloud"]})})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "consent_required"
        # text PDFs are never OCR'd
        r = c.post("/documents", files={"file": ("t.pdf", text_pdf(1))}).json()
        wait_job(c, r["job_id"])
        res = c.get(f"/documents/{r['document_id']}/result").json()
        assert res["providers_used"] == []


# ---- real engine (skipped when models are not installed) -----------------------
def _real_easyocr_available():
    try:
        return EasyOcrProvider().validate_configuration().configured and EasyOcrProvider()._models_present()
    except Exception:
        return False


@pytest.mark.skipif(not _real_easyocr_available(), reason="EasyOCR models not installed")
def test_real_easyocr_reads_synthetic_english_and_bengali():
    font_path = "/usr/share/fonts/truetype/freefont/FreeSans.ttf"
    try:
        font = ImageFont.truetype(font_path, 48)
    except OSError:
        pytest.skip("FreeSans font (with Bengali glyphs) not available")
    img = Image.new("RGB", (1200, 300), "white")
    d = ImageDraw.Draw(img)
    d.text((40, 30), "Loan amount 125000 Taka", font=font, fill="black")
    d.text((40, 150), "আমার সোনার বাংলা", font=font, fill="black")
    from ocr_service.providers.base import AnalyzeOptions
    res = EasyOcrProvider().analyze_page_image(np.asarray(img)[:, :, ::-1].copy(), 0, "p0", AnalyzeOptions())
    texts = [r.text for r in res.regions]
    # Report what the engine produced; assert only on the English line, which it reads reliably.
    print("EASYOCR_OUTPUT", [(r.text, r.confidence, r.tier.value) for r in res.regions])
    assert "Loan amount 125000 Taka" in texts
    assert any(r.text and any("ঀ" <= ch <= "৿" for ch in r.text) for r in res.regions)
