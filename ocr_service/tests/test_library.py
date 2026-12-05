"""Dashboard numbers, document summaries and search."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from ocr_service.api.app import create_app
from ocr_service.domain.models import (BBox, ConfidenceTier, DocumentResult, JobStatus, Page, Region, RegionSource,
                                       RegionType, UncertaintyKind, UNREADABLE)
from ocr_service.library import search, stats, summarize
from ocr_service.providers.registry import ProviderRegistry

from .conftest import docx_bytes, text_pdf, wait_job


def _region(i, text, tier, conf=None, verified=False, type_=RegionType.PRINTED_TEXT):
    return Region(id=f"p0-r{i}", page_index=0, type=type_, bbox=BBox(x0=0, y0=0, x1=0.5, y1=0.1), text=text,
                  confidence=conf, tier=tier, source=RegionSource.PROVIDER, human_verified=verified,
                  uncertainty=UncertaintyKind.NONE if text else UncertaintyKind.NOT_RECOGNISED)


def _doc(doc_id="a" * 32, created=None):
    page = Page(index=0, width_px=100, height_px=100, regions=[
        _region(0, "Loan Amount: 125000", ConfidenceTier.HIGH, 0.95),
        _region(1, "আমার সোনার বাংলা", ConfidenceTier.LOW, 0.45),
        _region(2, UNREADABLE, ConfidenceTier.LOW),
        _region(3, None, ConfidenceTier.UNKNOWN, type_=RegionType.IMAGE),
        _region(4, "Checked text", ConfidenceTier.LOW, 0.3, verified=True),
    ])
    r = DocumentResult(document_id=doc_id, filename="ঋণ আবেদন.pdf", media_type="application/pdf", size_bytes=10,
                       sha256="0" * 64, original_ref="x", page_count=1, pages=[page], status=JobStatus.COMPLETED)
    if created:
        r.created_at = created
    return r


def test_summary_counts_review_work_without_text():
    s = summarize(_doc())
    assert s["text_regions"] == 3 and s["needs_review"] == 2 and s["verified"] == 1
    assert s["avg_confidence"] == round((0.95 + 0.45 + 0.3) / 3, 3)
    assert s["tiers"] == {"high": 1, "medium": 0, "low": 2, "unknown": 0}
    assert "সোনার" not in str(s) and "125000" not in str(s)  # summaries never carry document text


def test_stats_timeline_and_week():
    now = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
    docs = [summarize(_doc("a" * 32, now)), summarize(_doc("b" * 32, now - timedelta(days=3))),
            summarize(_doc("c" * 32, now - timedelta(days=30)))]
    st = stats(docs, now=now)
    assert st["documents"] == 3 and st["this_week"] == 2 and st["needs_review"] == 6
    assert len(st["timeline"]) == 14 and st["timeline"][-1] == {"date": "2026-12-03", "documents": 1}
    assert st["by_kind"] == {"pdf": 3}


def test_search_bengali_and_english_with_snippets():
    docs = [_doc()]
    hit = search(docs, "সোনার")
    assert hit and hit[0]["matches"] == 1 and "সোনার" in hit[0]["snippets"][0]["text"]
    assert search(docs, "loan amount")[0]["snippets"][0]["region_id"] == "p0-r0"
    assert search(docs, "আবেদন")[0]["name_match"] is True
    assert search(docs, "nothing-like-this") == []
    assert search(docs, "   ") == []


def test_api_documents_stats_search(settings):
    with TestClient(create_app(settings, registry=ProviderRegistry())) as c:
        for name, data in (("report.pdf", text_pdf()), ("letter.docx", docx_bytes())):
            j = c.post("/documents", files={"file": (name, data)}).json()
            assert wait_job(c, j["job_id"])["status"] == "completed"
        docs = c.get("/documents").json()
        assert {d["filename"] for d in docs} == {"report.pdf", "letter.docx"}
        assert all("needs_review" in d and "words" in d for d in docs)
        st = c.get("/stats").json()
        assert st["documents"] == 2 and st["by_kind"] == {"pdf": 1, "word": 1} and st["this_week"] == 2
        body = [ln for ln in c.get(f"/documents/{docs[0]['document_id']}/export/txt").text.splitlines()
                if not ln.startswith("=====")]
        first_word = next(w for ln in body for w in ln.split() if w.isalpha() and len(w) > 3)
        found = c.get("/search", params={"q": first_word}).json()["results"]
        assert docs[0]["document_id"] in {r["document_id"] for r in found}
        assert c.get("/search", params={"q": " "}).json()["results"] == []
