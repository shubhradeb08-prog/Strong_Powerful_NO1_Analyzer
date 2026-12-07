"""Loan and bank tools: amounts in words, loan-file check, filling bank formats, batch Excel."""
import base64
import io
from decimal import Decimal

import docx
import openpyxl
import pytest
from fastapi.testclient import TestClient

from ocr_service.api.app import create_app
from ocr_service.domain.models import (BBox, ConfidenceTier, DocumentResult, JobStatus, Page, Region,
                                       RegionSource)
from ocr_service.forms.fields import extract_fields
from ocr_service.loan.amount_words import number_to_words_bn, number_to_words_en, words_to_number
from ocr_service.loan.batch import batch_workbook
from ocr_service.loan.check import BUILTIN_TEMPLATES, TemplateError, TemplateStore, check_loan_file, merged_values
from ocr_service.loan.fill import FillError, fill_format, sample_docx, sample_xlsx
from ocr_service.providers.registry import ProviderRegistry


# ---- amounts in words ----------------------------------------------------------------
@pytest.mark.parametrize("words,amount", [
    ("One Lakh Twenty Five Thousand Taka Only", 125000),
    ("Taka One Lac Twenty-Five Thousand only", 125000),
    ("one hundred twenty five thousand", 125000),
    ("Two Crore Fifty Lakh", 25_000_000),
    ("Five Thousand Two Hundred Fifty Taka and Fifty Paisa Only", Decimal("5250.50")),
    ("এক লক্ষ পঁচিশ হাজার টাকা মাত্র", 125000),
    ("পাঁচ হাজার দুইশত পঞ্চাশ টাকা", 5250),
    ("আটানব্বই হাজার সাতশো পঞ্চাশ টাকা মাত্র", 98750),
    ("উনত্রিশ হাজার", 29000),  # উ / ঊ spellings both accepted
])
def test_words_to_number(words, amount):
    assert words_to_number(words).value == Decimal(amount)


def test_words_ocr_slip_is_reported_and_junk_rejected():
    p = words_to_number("Ten Thousnad Taka Only")
    assert p.value == 10000 and p.read_as == [("Thousnad", "thousand")]
    bad = words_to_number("Rahim Uddin Only")
    assert bad.value is None and "Rahim" in bad.problem
    assert words_to_number("Taka Only").value is None


@pytest.mark.parametrize("n", [0, 7, 19, 99, 100, 101, 999, 1000, 5250, 98750, 125000, 2_500_000, 10_000_000,
                               123_456_789, 2_500_000_050])
def test_number_to_words_round_trip(n):
    assert words_to_number(number_to_words_en(n)).value == n
    assert words_to_number(number_to_words_bn(n)).value == n


def test_number_to_words_text():
    assert number_to_words_en(125000) == "One Lakh Twenty Five Thousand Taka Only"
    assert number_to_words_bn(125000) == "এক লক্ষ পঁচিশ হাজার টাকা মাত্র"
    assert number_to_words_en("1234.50").endswith("Taka and Fifty Paisa Only")


# ---- loan file check -------------------------------------------------------------------
def _doc(doc_id, filename, lines, tiers=None):
    regions = []
    for i, text in enumerate(lines):
        tier = (tiers or {}).get(i, ConfidenceTier.HIGH)
        regions.append(Region(id=f"p0-o{i:04d}", page_index=0, bbox=BBox(x0=0.1, y0=0.05 + i * 0.06, x1=0.8,
                                                                           y1=0.09 + i * 0.06),
                              text=text, confidence=0.9, tier=tier, source=RegionSource.PROVIDER))
    page = Page(index=0, width_px=1240, height_px=1754, regions=regions)
    d = DocumentResult(document_id=doc_id, filename=filename, media_type="image/png", size_bytes=1, sha256="0" * 64,
                       original_ref="x", page_count=1, pages=[page], status=JobStatus.COMPLETED)
    d.fields = extract_fields(page)
    return d


def nid_doc(name="KARIM HASAN"):
    return _doc("a" * 32, "nid.jpg", ["নাম: করিম হাসান", f"Name: {name}", "পিতা: মোঃ আব্দুল মালেক",
                                     "মাতা: রহিমা বেগম", "Date of Birth: 05 Mar 1990", "ID NO: 1234567890"])


def application_doc(words="One Lakh Twenty Five Thousand Taka Only", name="Karim Hasan"):
    return _doc("b" * 32, "application.pdf", [
        f"Applicant Name: {name}", "NID No: 1234567890", "Mobile: 01712345678", "Address: Mymensingh Sadar",
        "Loan Amount: 1,25,000/-", f"In Words: {words}", "Branch: Mymensingh", "Date: 04/12/2026"])


def tmpl(tid):
    return next(t for t in BUILTIN_TEMPLATES if t["id"] == tid)


def test_complete_loan_file_is_ready():
    res = check_loan_file([nid_doc(), application_doc()], tmpl("loan_file"))
    rows = {r["key"]: r for r in res["rows"]}
    assert rows["nid"]["status"] == "ok" and rows["name"]["status"] == "ok"  # same name, different case
    assert rows["father"]["source"]["filename"] == "nid.jpg"
    assert rows["loan_amount"]["normalized_value"] == "125000"
    assert [c["status"] for c in res["amount_checks"]] == ["match"]
    assert rows["installment"]["status"] == "not_found"  # optional
    assert res["ready"] is True
    assert res["suggestions"]["amount_in_words_bn"] == "এক লক্ষ পঁচিশ হাজার টাকা মাত্র"


def test_words_mismatch_conflict_and_missing_are_reported():
    app = application_doc(words="One Lakh Twenty Thousand Taka Only", name="Rahim Uddin")
    res = check_loan_file([nid_doc(), app], tmpl("loan_file"))
    rows = {r["key"]: r for r in res["rows"]}
    amt = res["amount_checks"][0]
    assert amt["status"] == "mismatch" and amt["words_amount"] == "120000" and amt["figure"]["amount"] == "125000"
    assert rows["amount_in_words"]["status"] == "check"
    assert rows["name"]["status"] == "conflict" and "Rahim Uddin" in rows["name"]["note"]
    res2 = check_loan_file([app], tmpl("loan_file"))
    r2 = {r["key"]: r for r in res2["rows"]}
    assert r2["father"]["status"] == "missing" and res2["ready"] is False


def test_low_confidence_value_needs_checking():
    d = _doc("c" * 32, "x.png", ["NID No: 1234567890"], tiers={0: ConfidenceTier.LOW})
    rows = {r["key"]: r for r in check_loan_file([d], tmpl("nid_card"))["rows"]}
    assert rows["nid"]["status"] == "check"


def test_custom_templates(tmp_path):
    store = TemplateStore(tmp_path / "t")
    t = store.create("Agri loan", [{"label": "Father's Name"}, {"key": "loan_amount", "required": False},
                                   {"label": "Crop Type"}])
    assert t["id"] == "my_agri_loan" and [f["key"] for f in t["fields"]] == ["father", "loan_amount", "custom:Crop Type"]
    assert store.create("Agri loan", [{"key": "nid"}])["id"] == "my_agri_loan_2"  # never overwrites
    d = _doc("d" * 32, "a.png", ["Crop Type: Boro rice", "Father's Name: Abdul"])
    rows = {r["label"]: r for r in check_loan_file([d], store.get("my_agri_loan"))["rows"]}
    assert rows["Crop Type"]["value"] == "Boro rice" and rows["Father's Name"]["value"] == "Abdul"
    with pytest.raises(TemplateError):
        store.delete("nid_card")
    store.delete("my_agri_loan")
    assert "my_agri_loan" not in [x["id"] for x in store.list()]
    with pytest.raises(TemplateError):
        store.create("", [{"key": "nid"}])
    with pytest.raises(TemplateError):
        store.create("x", [{"key": "not_a_field"}])


# ---- filling bank formats ----------------------------------------------------------------
def _values():
    values, warnings = merged_values([nid_doc(), application_doc()], tmpl("loan_file"))
    assert warnings == []
    return values


def test_no_amount_words_are_filled_when_figures_and_words_disagree():
    values, warnings = merged_values([application_doc(words="One Lakh Taka Only")], tmpl("loan_file"))
    assert "amount_in_words" not in values and "amount_in_words_bn" not in values
    assert values["loan_amount"] == "1,25,000/-" and "does not match" in warnings[0]
    out, _, rep = fill_format(sample_docx(), "f.docx", values)
    assert {x["key"] for x in rep.no_value} >= {"amount_in_words_bn"}
    cells = {r.cells[0].text: r.cells[1].text for r in docx.Document(io.BytesIO(out)).tables[0].rows}
    assert cells["In Words"] == ""


def test_fill_word_placeholders_labels_and_tables():
    out, kind, rep = fill_format(sample_docx(), "format.docx", _values())
    assert kind == "docx"
    d = docx.Document(io.BytesIO(out))
    text = "\n".join(p.text for p in d.paragraphs)
    assert "Applicant Name: KARIM HASAN" in text or "Applicant Name: Karim Hasan" in text
    assert "আবেদনকারীর নাম: করিম হাসান" in text and "NID No: 1234567890" in text
    assert "Mobile: 01712345678" in text and "Address: Mymensingh Sadar" in text  # "Label: ____" blanks
    assert "এক লক্ষ পঁচিশ হাজার টাকা মাত্র" in text
    cells = {r.cells[0].text: r.cells[1].text for r in d.tables[0].rows}
    assert cells["Loan Amount"] == "1,25,000/-" and cells["Branch"] == "Mymensingh"
    assert cells["In Words"] == "One Lakh Twenty Five Thousand Taka Only"
    assert not rep.no_value and not rep.unknown
    assert {f["key"] for f in rep.filled} >= {"name", "nid", "mobile", "loan_amount", "branch", "today"}


def test_fill_word_reports_unknown_and_missing_and_keeps_filled_text():
    d = docx.Document()
    d.add_paragraph("Guarantor: {{guarantor}} / Ref: {{reference code}}")
    d.add_paragraph("Branch: Dhaka Main")  # already written: left alone
    p = d.add_paragraph()
    p.add_run("Name: ").bold = True
    p.add_run("{{name}}").italic = True
    buf = io.BytesIO()
    d.save(buf)
    out, _, rep = fill_format(buf.getvalue(), "f.docx", _values())
    d2 = docx.Document(io.BytesIO(out))
    assert d2.paragraphs[0].text == "Guarantor: {{guarantor}} / Ref: {{reference code}}"
    assert d2.paragraphs[1].text == "Branch: Dhaka Main"
    assert d2.paragraphs[2].runs[1].text in ("KARIM HASAN", "Karim Hasan") and d2.paragraphs[2].runs[1].italic
    assert rep.unknown == ["reference code"] and rep.no_value[0]["key"] == "guarantor"


def test_fill_excel_labels_placeholders_and_numbers():
    out, kind, rep = fill_format(sample_xlsx(), "format.xlsx", _values())
    ws = openpyxl.load_workbook(io.BytesIO(out)).active
    got = {ws.cell(row=r, column=1).value: ws.cell(row=r, column=2).value for r in range(3, 13)}
    assert got["NID No"] == "1234567890" and got["Mother's Name"] == "রহিমা বেগম"
    assert got["Loan Amount"] == 125000  # a real number, so Excel can add it up
    assert got["কথায়"] == "এক লক্ষ পঁচিশ হাজার টাকা মাত্র"
    assert not rep.warnings


def test_fill_rejects_old_and_wrong_formats():
    with pytest.raises(FillError, match="save it as .docx"):
        fill_format(b"\xd0\xcf\x11\xe0", "old.doc", {})
    with pytest.raises(FillError):
        fill_format(b"not a zip", "x.docx", {})


def test_batch_workbook_has_a_row_per_document():
    data = batch_workbook([nid_doc(), application_doc(words="Ten Taka Only")], tmpl("loan_file"))
    wb = openpyxl.load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["Documents", "To check", "Amount in words"]
    ws = wb["Documents"]
    assert [c.value for c in ws[1]][:4] == ["File", "Status", "Pages", "Ready"]
    assert ws.cell(row=2, column=1).value == "nid.jpg" and ws.max_row == 3
    amounts = wb["Amount in words"]
    assert amounts.cell(row=2, column=6).value == "mismatch"


# ---- API ----------------------------------------------------------------------------------
@pytest.fixture
def client(settings):
    app = create_app(settings, registry=ProviderRegistry())
    with TestClient(app) as c:
        for d in (nid_doc(), application_doc()):
            app.state.storage.save_result(d)
        yield c


def test_api_templates_check_and_words(client):
    t = client.get("/loan/templates").json()
    assert {x["id"] for x in t["templates"]} >= {"nid_card", "loan_application", "sanction_letter", "loan_file"}
    assert any(k["key"] == "amount_in_words" for k in t["known_fields"])
    made = client.post("/loan/templates", json={"name": "SME", "fields": [{"key": "nid"}, {"label": "Trade Licence"}]})
    assert made.status_code == 201
    assert client.delete(f"/loan/templates/{made.json()['id']}").json() == {"ok": True}
    assert client.delete("/loan/templates/nid_card").status_code == 400
    r = client.post("/loan/check", json={"document_ids": ["a" * 32, "b" * 32], "template_id": "loan_file"}).json()
    assert r["ready"] is True and r["counts"]["missing"] == 0
    assert client.post("/loan/check", json={"document_ids": [], "template_id": "loan_file"}).status_code == 400
    assert client.post("/loan/check", json={"document_ids": ["a" * 32], "template_id": "nope"}).status_code == 404
    w = client.get("/loan/words", params={"amount": "১,২৫,০০০"}).json()
    assert w["words_en"] == "One Lakh Twenty Five Thousand Taka Only"
    assert client.get("/loan/words", params={"words": "এক লক্ষ টাকা"}).json()["amount"] == "100000"
    assert client.get("/loan/words", params={"amount": "abc"}).status_code == 400


def test_api_fill_batch_and_samples(client, settings):
    before = sorted(p.name for p in settings.data_dir.rglob("*"))
    fmt = client.get("/loan/sample-format/docx")
    assert fmt.status_code == 200
    r = client.post("/loan/fill", files={"file": ("ঋণ ফরম.docx", fmt.content)},
                    data={"document_ids": f"{'a' * 32},{'b' * 32}", "template_id": "loan_file"}).json()
    out = docx.Document(io.BytesIO(base64.b64decode(r["file_base64"])))
    assert any("1234567890" in p.text for p in out.paragraphs) and r["report"]["filled"]
    assert sorted(p.name for p in settings.data_dir.rglob("*")) == before  # the format is not stored
    bad = client.post("/loan/fill", files={"file": ("x.xls", b"\xd0\xcf")}, data={"document_ids": "a" * 32})
    assert bad.status_code == 400 and ".xlsx" in bad.json()["detail"]
    x = client.post("/loan/batch.xlsx", json={"document_ids": ["a" * 32, "b" * 32], "template_id": "nid_card"})
    assert x.status_code == 200 and openpyxl.load_workbook(io.BytesIO(x.content))["Documents"].max_row == 3
    assert client.get("/loan/sample-format/xlsx").status_code == 200
    assert client.get("/loan/sample-format/pdf").status_code == 400
