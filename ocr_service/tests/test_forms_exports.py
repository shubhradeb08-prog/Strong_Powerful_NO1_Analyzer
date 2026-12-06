import io
import json

import cv2
import docx
import numpy as np
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from ocr_service.api.app import create_app
from ocr_service.domain.models import BBox, ConfidenceTier, Page, Region, RegionSource, RegionType, TableData, UncertaintyKind
from ocr_service.forms.fields import (
    detect_checkboxes, extract_fields, label_checkboxes, parse_date, parse_number, to_ascii_digits,
)
from ocr_service.providers.easyocr_provider import EasyOcrProvider
from ocr_service.providers.registry import ProviderRegistry

from .conftest import docx_bytes, png_bytes, scanned_pdf, text_page, text_pdf, wait_job
from .test_ocr import StubReader


def line(i, text, x0, y0, x1, y1, tier=ConfidenceTier.HIGH, unc=UncertaintyKind.NONE):
    return Region(id=f"l{i}", page_index=0, bbox=BBox(x0=x0, y0=y0, x1=x1, y1=y1), text=text,
                  source=RegionSource.PROVIDER, tier=tier, uncertainty=unc)


def test_bengali_digits_and_numbers():
    assert to_ascii_digits("১২৫০০০") == "125000"
    assert parse_number("৳ ১,২৫,০০০") == "125000"
    assert parse_number("125,000.50 Tk") == "125000.50"
    assert parse_number("12a5") is None


@pytest.mark.parametrize("text,iso,problem", [
    ("25/12/2026", "2026-12-25", None),
    ("২৫-১২-২০২৬", "2026-12-25", None),
    ("2026-12-25", "2026-12-25", None),
    ("03/04/2026", "2026-04-03", "day and month could be swapped"),
    ("31/02/2026", None, "impossible date"),
    ("12/05/26", None, "two-digit year is ambiguous"),
])
def test_date_validation(text, iso, problem):
    assert parse_date(text) == (iso, problem)


def test_inline_and_side_by_side_fields():
    page = Page(index=0, regions=[
        line(0, "Name: Rahim Uddin", 0.1, 0.1, 0.5, 0.13),
        line(1, "Loan Amount:", 0.1, 0.2, 0.3, 0.23),
        line(2, "১,২৫,০০০", 0.35, 0.2, 0.5, 0.23, tier=ConfidenceTier.LOW, unc=UncertaintyKind.LOW_ENGINE_CONFIDENCE),
        line(3, "Date:", 0.1, 0.3, 0.2, 0.33),
        line(4, "31/02/2026", 0.25, 0.3, 0.4, 0.33),
        line(5, "Remarks:", 0.1, 0.5, 0.25, 0.53),
    ])
    f = {x.label: x for x in extract_fields(page)}
    assert f["Name"].value == "Rahim Uddin" and f["Name"].value_type.value == "text"
    amt = f["Loan Amount"]
    assert amt.value == "১,২৫,০০০" and amt.normalized_value == "125000" and amt.valid is True
    assert amt.tier == ConfidenceTier.LOW and any("uncertain" in w for w in amt.warnings)
    assert f["Date"].valid is False and f["Date"].value == "31/02/2026"  # kept exactly as read
    assert f["Remarks"].value is None and f["Remarks"].valid is None


def test_two_column_table_becomes_fields():
    reg = Region(id="t", page_index=0, type=RegionType.TABLE, source=RegionSource.DOCX, text="x",
                 tier=ConfidenceTier.HIGH, table=TableData(n_rows=2, n_cols=2, cells=[["Amount", "1234"], ["Date", "01/13/2026"]]))
    f = {x.label: x for x in extract_fields(Page(index=0, regions=[reg]))}
    assert f["Amount"].normalized_value == "1234"
    assert f["Date"].valid is False  # month 13 does not exist; not silently swapped


def _form_image():
    img = np.full((1200, 1000, 3), 255, np.uint8)
    cv2.rectangle(img, (100, 200), (130, 230), (0, 0, 0), 2)  # unchecked
    cv2.rectangle(img, (100, 300), (130, 330), (0, 0, 0), 2)  # checked
    cv2.line(img, (104, 304), (126, 326), (0, 0, 0), 3)
    cv2.line(img, (126, 304), (104, 326), (0, 0, 0), 3)
    cv2.putText(img, "OD0 text", (300, 500), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 2)
    return img


def test_checkbox_detection_and_labels():
    boxes = detect_checkboxes(_form_image(), 0)
    assert sorted(b.text for b in boxes) == ["[ ]", "[x]"]
    page = Page(index=0, regions=[line(0, "Salaried", 0.15, 0.165, 0.3, 0.195), line(1, "Business", 0.15, 0.248, 0.3, 0.278)])
    fields = {f.label: f for f in label_checkboxes(page, boxes)}
    assert fields["Salaried"].normalized_value == "unchecked"
    assert fields["Business"].normalized_value == "checked"


def test_text_letters_are_not_checkboxes():
    assert detect_checkboxes(text_page(), 0) == []


# ---- API exports -------------------------------------------------------------------
@pytest.fixture
def ocr_client(settings):
    reg = ProviderRegistry()
    reg.register(EasyOcrProvider(reader_factory=lambda *a: StubReader(items=[
        ([[100, 100], [600, 100], [600, 150], [100, 150]], "Loan Amount: 125000", 0.93),
        ([[100, 300], [500, 300], [500, 350], [100, 350]], "আমার সনার বাংলা", 0.49),
    ])))
    with TestClient(create_app(settings, registry=reg)) as c:
        yield c


def _process(c, name, data):
    r = c.post("/documents", files={"file": (name, data)}).json()
    wait_job(c, r["job_id"])
    return r["document_id"]


def test_docx_export_highlights_low_confidence(ocr_client):
    doc = _process(ocr_client, "s.png", png_bytes(text_page()))
    r = ocr_client.get(f"/documents/{doc}/export/docx")
    assert r.status_code == 200
    d = docx.Document(io.BytesIO(r.content))
    runs = {run.text: run for p in d.paragraphs for run in p.runs}
    assert runs["আমার সনার বাংলা"].font.highlight_color is not None
    assert runs["Loan Amount: 125000"].font.highlight_color is None
    assert any("Loan Amount" in c.text for t in d.tables for row in t.rows for c in row.cells)


def test_searchable_pdf_has_invisible_text_at_region_positions(ocr_client):
    doc = _process(ocr_client, "s.png", png_bytes(text_page()))
    r = ocr_client.get(f"/documents/{doc}/export/pdf")
    assert r.status_code == 200
    pdf = fitz.open(stream=r.content, filetype="pdf")
    text = pdf[0].get_text()
    assert "Loan Amount: 125000" in text and "আমার" in text
    hits = pdf[0].search_for("Loan Amount")
    W, H = pdf[0].rect.width, pdf[0].rect.height
    assert hits and abs(hits[0].x0 / W - 100 / 1240) < 0.02 and abs(hits[0].y0 / H - 100 / 1754) < 0.03


def test_searchable_pdf_keeps_text_pdf_pages_and_rejects_docx(ocr_client):
    doc = _process(ocr_client, "t.pdf", text_pdf(2))
    pdf = fitz.open(stream=ocr_client.get(f"/documents/{doc}/export/pdf").content, filetype="pdf")
    assert pdf.page_count == 2 and "Heading for page 2" in pdf[1].get_text()
    doc = _process(ocr_client, "w.docx", docx_bytes())
    assert ocr_client.get(f"/documents/{doc}/export/pdf").status_code == 400


def test_fields_in_result_and_page_image(ocr_client):
    doc = _process(ocr_client, "s.png", png_bytes(text_page()))
    res = ocr_client.get(f"/documents/{doc}/result").json()
    f = next(x for x in res["fields"] if x["label"] == "Loan Amount")
    assert f["normalized_value"] == "125000" and f["value_type"] == "number"
    img = ocr_client.get(f"/documents/{doc}/pages/0/image")
    assert img.status_code == 200 and img.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert ocr_client.get(f"/documents/{doc}/pages/9/image").status_code == 404


def test_reprocess_keeps_history(ocr_client, settings):
    doc = _process(ocr_client, "s.png", png_bytes(text_page()))
    res = ocr_client.get(f"/documents/{doc}/result").json()
    rid = next(r["id"] for r in res["pages"][0]["regions"] if r["text"] == "আমার সনার বাংলা")
    ocr_client.post(f"/documents/{doc}/corrections", json={"region_id": rid, "new_text": "আমার সোনার বাংলা"})
    j = ocr_client.post(f"/documents/{doc}/reprocess", json={}).json()
    wait_job(ocr_client, j["job_id"])
    res2 = ocr_client.get(f"/documents/{doc}/result").json()
    assert res2["corrections"][0]["new_text"] == "আমার সোনার বাংলা"
    assert len(list((settings.data_dir / doc / "results").glob("result_v*.json"))) == 3
    assert (settings.data_dir / doc / "original").exists()


def test_checkboxes_on_text_heavy_form_ignore_letters():
    """Regression: round letters (o, a, e, O) and their inner holes were taken for boxes."""
    from .conftest import loan_form
    boxes = detect_checkboxes(loan_form(), 0)
    assert sorted(b.text for b in boxes) == ["[ ]", "[ ]", "[x]"]
