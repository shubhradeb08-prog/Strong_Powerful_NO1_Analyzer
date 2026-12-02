import csv
import io
import json
import logging
import threading

import pytest
from fastapi.testclient import TestClient

from ocr_service.api.app import create_app
from ocr_service.domain.models import DocumentResult, JobStatus, ProcessingOptions
from ocr_service.pipeline import Pipeline
from ocr_service.providers.base import OcrProvider, ProviderInfo, ProviderStatus
from ocr_service.providers.registry import ConsentError, ProviderRegistry, check_upload_consent
from ocr_service.storage import Storage
from ocr_service.validation import validate_upload

from .conftest import docx_bytes, png_bytes, scanned_pdf, text_page, text_pdf, wait_job


@pytest.fixture
def client(settings):
    # Empty registry: these tests cover local analysis without OCR (see test_ocr.py).
    with TestClient(create_app(settings, registry=ProviderRegistry())) as c:
        yield c


def upload(client, name, data, options=None, headers=None):
    files = {"file": (name, data)}
    form = {"options": json.dumps(options)} if options else {}
    return client.post("/documents", files=files, data=form, headers=headers or {})


def process(client, name, data, options=None):
    r = upload(client, name, data, options)
    assert r.status_code == 202, r.text
    body = r.json()
    job = wait_job(client, body["job_id"])
    res = client.get(f"/documents/{body['document_id']}/result").json()
    return body, job, res


def test_text_pdf_extracts_native_text_with_coordinates(client):
    _, job, res = process(client, "a.pdf", text_pdf(2))
    assert job["status"] == "completed" and job["progress"] == 100
    assert res["page_count"] == 2 and res["uploaded_to_cloud"] is False
    p0 = res["pages"][0]
    assert p0["has_text_layer"] is True and p0["rendered_ref"]
    texts = [r for r in p0["regions"] if r["text"]]
    assert texts[0]["source"] == "native_pdf_text" and texts[0]["block_kind"] == "heading"
    assert "Heading for page 1" in texts[0]["text"]
    b = texts[0]["bbox"]
    assert 0 <= b["x0"] < b["x1"] <= 1 and 0 <= b["y0"] < b["y1"] <= 1
    assert [t["stage"] for t in res["timings"]][:3] == ["register", "metadata", "render"]


def test_scanned_pdf_gets_layout_but_no_invented_text(client):
    _, job, res = process(client, "scan.pdf", scanned_pdf(text_page(two_columns=True), pages=2, blank_last=True))
    assert job["status"] == "completed"
    p0, p1 = res["pages"]
    assert p0["has_text_layer"] is False
    assert all(r["text"] is None for r in p0["regions"]), "no text may be invented without OCR"
    assert sum(r["source"] == "local_layout" for r in p0["regions"]) >= 2
    assert any(r["type"] == "image" for r in p0["regions"])  # the scan is an embedded image
    assert len(p0["variants"]) >= 3 and all(v["applied"] for v in p0["variants"])
    assert p1["is_blank"] is True and not p1["variants"]
    assert any(w["code"] == "text_not_recognised" for w in res["warnings"])


def test_image_upload_and_exports(client):
    body, _, res = process(client, "photo.png", png_bytes(text_page()))
    doc = body["document_id"]
    assert res["media_type"] == "image/png" and res["pages"][0]["quality"]["width_px"] == 1240
    txt = client.get(f"/documents/{doc}/export/txt").text
    assert "===== Page 1 =====" in txt and "[NOT RECOGNISED]" in txt
    rows = list(csv.reader(io.StringIO(client.get(f"/documents/{doc}/export/csv").text)))
    assert rows[0][0] == "page" and len(rows) == 1 + len(res["pages"][0]["regions"])
    j = client.get(f"/documents/{doc}/export/json").json()
    assert j["document_id"] == doc
    assert client.get(f"/documents/{doc}/export/xlsx").status_code == 400


def test_docx_extraction_keeps_order_and_tables(client):
    _, job, res = process(client, "w.docx", docx_bytes())
    assert job["status"] == "completed"
    regs = res["pages"][0]["regions"]
    kinds = [r["block_kind"] for r in regs]
    assert kinds == ["header", "heading", "paragraph", "table", "paragraph"]
    table = regs[3]["table"]
    assert table["n_rows"] == 2 and table["cells"][1] == ["Amount", "1234"]
    assert all(r["bbox"] is None and r["source"] == "docx" for r in regs)


@pytest.mark.parametrize("data,code", [
    (text_pdf(1, password="secret"), "password_protected"),
    (b"%PDF-1.7\n" + b"\x00" * 200, "corrupt_file"),
])
def test_bad_pdfs_fail_cleanly(client, data, code):
    _, job, res = process(client, "x.pdf", data)
    assert job["status"] == "failed"
    assert res["errors"][0]["code"] == code


def test_unsupported_upload_rejected(client):
    r = upload(client, "a.pdf", b"just text pretending to be a pdf")
    assert r.status_code == 415


def test_too_many_pages(client, settings):
    _, job, res = process(client, "many.pdf", text_pdf(settings.max_pages + 1))
    assert job["status"] == "failed" and res["errors"][0]["code"] == "too_many_pages"


def test_corrections_are_versioned(client, settings):
    body, _, res = process(client, "a.pdf", text_pdf(1))
    doc = body["document_id"]
    rid = next(r["id"] for r in res["pages"][0]["regions"] if r["text"])
    r = client.post(f"/documents/{doc}/corrections", json={"region_id": rid, "new_text": "Fixed", "note": "typo"})
    assert r.status_code == 200
    res2 = client.get(f"/documents/{doc}/result").json()
    reg = next(x for x in res2["pages"][0]["regions"] if x["id"] == rid)
    assert reg["text"] == "Fixed" and reg["human_verified"] is True
    assert res2["corrections"][0]["previous_text"].startswith("Heading")
    versions = list((settings.data_dir / doc / "results").glob("result_v*.json"))
    assert len(versions) == 2


def test_review_queue_ranked(client):
    body, _, _ = process(client, "scan.png", png_bytes(text_page()))
    regs = client.get(f"/documents/{body['document_id']}/review").json()["regions"]
    assert [r["review_rank"] for r in regs] == list(range(1, len(regs) + 1))


def test_delete_and_purge(client, settings):
    body, _, _ = process(client, "a.pdf", text_pdf(1))
    doc = body["document_id"]
    assert client.delete(f"/documents/{doc}").status_code == 200
    assert not (settings.data_dir / doc).exists()
    assert client.get(f"/documents/{doc}/result").status_code == 404
    assert client.delete("/documents/../../etc").status_code in (400, 404, 405)
    process(client, "b.pdf", text_pdf(1))
    assert client.delete("/documents").status_code == 400
    assert client.delete("/documents?confirm=true").json()["deleted"] == 1


def test_idempotency_key(client):
    data = text_pdf(1)
    a = upload(client, "a.pdf", data, headers={"Idempotency-Key": "k1"}).json()
    b = upload(client, "a.pdf", data, headers={"Idempotency-Key": "k1"}).json()
    assert a["job_id"] == b["job_id"] and b["idempotent_replay"] is True
    wait_job(client, a["job_id"])


def test_cancellation_reports_partial(settings):
    storage = Storage(settings.data_dir)
    pipe = Pipeline(settings, storage, ProviderRegistry())
    data = scanned_pdf(text_page(), pages=3)
    det = validate_upload(data, settings)
    res = DocumentResult(document_id="c" * 32, filename="x.pdf", media_type=det.media_type,
                         size_bytes=len(data), sha256="0", original_ref="x")
    ev = threading.Event()
    seen = []

    def progress(stage, pct, msg):
        seen.append(stage)
        if stage == "quality":
            ev.set()

    out = pipe.run(res, data, det, ProcessingOptions(), progress, ev)
    assert out.status == JobStatus.CANCELLED
    assert out.page_count == 3 and len(out.pages) == 3  # partial data kept
    assert "variants" not in [t.stage for t in out.timings]
    assert storage.load_result(res.document_id).status == JobStatus.CANCELLED


# ---- privacy / consent ---------------------------------------------------
class _TestOnlyProvider(OcrProvider):
    """Test double used only to exercise the consent gate. Never registered in the app."""

    def __init__(self, configured: bool):
        self._configured = configured
        self.calls = 0

    @property
    def info(self):
        return ProviderInfo("test_cloud", "Test cloud", "nowhere", "n/a", ("application/pdf",), 10, True, True)

    def analyze_document(self, *a, **k):
        self.calls += 1
        raise AssertionError("must not be called before Stage 5 routing")

    def analyze_region(self, *a, **k):
        raise AssertionError

    def validate_configuration(self):
        return ProviderStatus(configured=self._configured, message="" if self._configured else "missing key",
                              missing_settings=[] if self._configured else ["TEST_KEY"])

    def health_check(self):
        return self.validate_configuration()


def test_no_upload_without_explicit_consent():
    reg = ProviderRegistry()
    reg.register(_TestOnlyProvider(configured=True))
    assert not check_upload_consent(reg, [], True).allowed
    assert not check_upload_consent(reg, ["test_cloud"], False).allowed
    assert check_upload_consent(reg, ["test_cloud"], True).allowed
    with pytest.raises(ConsentError):
        check_upload_consent(reg, ["unknown"], True)
    reg2 = ProviderRegistry()
    reg2.register(_TestOnlyProvider(configured=False))
    with pytest.raises(ConsentError) as e:
        check_upload_consent(reg2, ["test_cloud"], True)
    assert e.value.code == "provider_not_configured"


def test_rejects_upload_to_unknown_provider(client):
    assert client.get("/providers").json()["providers"] == []
    r = upload(client, "a.pdf", text_pdf(1), options={"allow_cloud_upload": True, "provider_ids": ["azure"]})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "unknown_provider"


def test_document_text_not_logged(client, caplog):
    caplog.set_level(logging.DEBUG)
    process(client, "a.pdf", text_pdf(1))
    assert "synthetic body text" not in caplog.text
    assert "Heading for page" not in caplog.text
