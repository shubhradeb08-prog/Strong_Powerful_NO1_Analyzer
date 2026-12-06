"""LoanSuite: field list, reading LoanSuite's own export, values in LoanSuite keys, dag rows."""
import io
from decimal import Decimal

import openpyxl
import pytest
from fastapi.testclient import TestClient

from ocr_service.api.app import create_app
from ocr_service.domain.models import (BBox, ConfidenceTier, DocumentResult, JobStatus, Page, Region, RegionSource,
                                       RegionType, TableData)
from ocr_service.forms.fields import extract_fields
from ocr_service.loansuite import catalog
from ocr_service.loansuite.export import field_list_workbook, values_workbook
from ocr_service.loansuite.setup_book import (ProfileStore, SetupError, clean_key, parse_numbers, profile_fields,
                                              read_book)
from ocr_service.loansuite.values import (RoleError, area_acres, case_values, dag_lines, khatian_kind, normalise,
                                          parse_role)
from ocr_service.providers.registry import ProviderRegistry


def _doc(doc_id, filename, lines, tiers=None, table=None):
    regions = []
    for i, text in enumerate(lines):
        regions.append(Region(id=f"p0-o{i:04d}", page_index=0, bbox=BBox(x0=0.1, y0=0.03 + i * 0.035, x1=0.8,
                                                                           y1=0.055 + i * 0.035),
                              text=text, confidence=0.9, tier=(tiers or {}).get(i, ConfidenceTier.HIGH),
                              source=RegionSource.PROVIDER))
    if table:
        regions.append(Region(id="p0-t0", page_index=0, type=RegionType.TABLE, bbox=BBox(x0=0.1, y0=0.8, x1=0.9, y1=0.95),
                              table=TableData(n_rows=len(table), n_cols=len(table[0]), cells=table),
                              source=RegionSource.PROVIDER))
    page = Page(index=0, width_px=1240, height_px=1754, regions=regions)
    d = DocumentResult(document_id=doc_id, filename=filename, media_type="image/png", size_bytes=1, sha256="0" * 64,
                       original_ref="x", page_count=1, pages=[page], status=JobStatus.COMPLETED)
    d.fields = extract_fields(page)
    return d


# fictional papers, as in the analyzer's test-paper set
def application_bn():
    return _doc("a" * 32, "application.png", [
        "ঋণের আবেদনপত্র", "আবেদনকারীর নাম: মোঃ শফিকুল ইসলাম", "পিতার নাম: মোঃ আব্দুল জলিল",
        "মাতার নাম: রোকেয়া বেগম", "জন্ম তারিখ: ১২/০৮/১৯৮৫", "জাতীয় পরিচয়পত্র নম্বর: ৯৯৯০০১২৩৪৫",
        "মোবাইল নম্বর: ০১৯০০০০০০০১", "ঋণের পরিমাণ: ৩,৫০,০০০ টাকা", "টাকা (কথায়): তিন লক্ষ পঞ্চাশ হাজার টাকা মাত্র",
        "ঋণের মেয়াদ: ৩৬ মাস", "জামিনদারের নাম: কামাল হোসেন", "শাখা: শাপলাপুর", "তারিখ: ১০/১১/২০২৬"])


def application_en():
    return _doc("b" * 32, "application_en.png", [
        "LOAN APPLICATION FORM", "Applicant Name: Md. Shafiqul Islam", "Father's Name: Md. Abdul Jalil",
        "NID No: 9990012345", "Mobile No: 01900000001", "Loan Amount: 350,000"])


def guarantor_nid():
    return _doc("c" * 32, "guarantor_nid.jpg", [
        "নাম: কামাল হোসেন", "Name: KAMAL HOSSAIN", "পিতা: মোঃ ইউসুফ আলী", "মাতা: সালেহা বেগম",
        "Date of Birth: 02 Jan 1980", "ID NO: 9990054321"])


def khatian():
    return _doc("d" * 32, "khatian.png", [
        "বি.এস. খতিয়ানের তথ্য (নমুনা)", "খতিয়ান নং: ২১৭", "মৌজা: নীলকান্তপুর", "জে.এল. নং: ৪৩", "উপজেলা: শাপলাপুর",
        "জেলা: ময়মনসিংহ", "মালিকের নাম: মোঃ আব্দুল জলিল", "মোট জমি: ৪১ শতাংশ",
        "দাগ নং জমির শ্রেণি পরিমাণ (শতাংশ)", "১০৪৫ নাল ৩৩", "১০৪৭ ভিটি ০৮", "মোট ৪১"])


def mutation():
    return _doc("e" * 32, "mutation.png", [
        "নামজারি ও জমাখারিজ আদেশ (নমুনা)", "মোকদ্দমা নং: ৮৪২/২০২৫-২৬", "মৌজা: নীলকান্তপুর", "জে.এল. নং: ৪৩",
        "পূর্বের খতিয়ান নং: ২১৭", "নতুন খতিয়ান নং: ৮৫৬", "দাগ নং: ১০৪৫, ১০৪৭", "জমির পরিমাণ: ৪১ শতাংশ",
        "হস্তান্তরের সূত্র: হেবা দলিল নং ৫৬৭৮/২০২৫", "আদেশের তারিখ: ১৫/০৯/২০২৫"])


def dakhila():
    return _doc("f" * 32, "dakhila.png", [
        "ভূমি উন্নয়ন কর পরিশোধের রসিদ (নমুনা)", "রসিদ নং: ০০৪৫১২", "হোল্ডিং নং: ৩১২", "খতিয়ান নং: ৮৫৬",
        "মৌজা: নীলকান্তপুর", "অর্থবছর: ২০২৬-২৭", "পরিশোধের তারিখ: ২৫/১০/২০২৬"])


def deed(doc_id="1" * 32, no="৫৬৭৮/২০২৫", date="১৯/০৪/২০২৫"):
    return _doc(doc_id, "deed.png", [f"দলিল নং: {no}", f"দলিলের তারিখ: {date}", "দাতার নাম: মোঃ আব্দুল জলিল",
                                     "গ্রহীতার নাম: মোঃ শফিকুল ইসলাম", "সাব-রেজিস্ট্রি অফিস: শাপলাপুর"])


def _by_key(vals):
    return {v["key"]: v for v in vals}


# ---- field list ---------------------------------------------------------------------------
def test_catalogue_is_consistent():
    from ocr_service.forms.fields import KNOWN_LABELS

    keys = [f.key for f in catalog.FIELDS]
    assert len(keys) == len(set(keys))
    for f in catalog.FIELDS:
        assert f.kind in catalog.TYPING and f.scope in ("case", "guarantor", "tofsil", "dag")
        assert f.source in ("paper", "typed", "computed") and f.status in ("documented", "suggested", "screen")
        for r in f.reads + (f.combine or ()):
            assert r.split(":")[-1] in KNOWN_LABELS, (f.key, r)
    documented = {f.key for f in catalog.FIELDS if f.status == "documented"}
    assert {"proprietor_name_bn", "father_name", "mobile_no", "guarantor_mobile", "loan_amount", "letter_date",
            "land_deed_no_date", "row.khatian_brs", "row.area", "land_total_area"} <= documented


@pytest.mark.parametrize("kind,raw,want", [
    ("টাকা", "৩,৫০,০০০ টাকা", "350000"), ("টাকা", "Tk. 1,25,000/-", "125000"), ("তারিখ", "১০/১১/২০২৬", "10.11.2026"),
    ("তারিখ", "05 Mar 1990", "05.03.1990"), ("এনআইডি", "৯৯৯০ ০১২ ৩৪৫", "9990012345"),
    ("মোবাইল", "+880 1900-000001", "01900000001"), ("শতাংশ", "12% per annum", "12"), ("সংখ্যা", "৩৬ মাস", "36"),
    ("জমির পরিমাণ", "৪১ শতাংশ", "0.4100"), ("জমির পরিমাণ", "1.25 একর", "1.2500"), ("লেখা", "  মোঃ   করিম ", "মোঃ করিম"),
])
def test_values_are_typed_the_loansuite_way(kind, raw, want):
    assert normalise(kind, raw)[0] == want


def test_bad_values_say_why():
    assert normalise("মোবাইল", "0190000")[1] == ["a mobile number has 11 digits starting 01"]
    assert normalise("এনআইডি", "12345")[1] == ["an NID has 10, 13 or 17 digits"]
    assert area_acres("২ বিঘা")[0] is None
    assert area_acres("৩৩")[1].startswith("unit not written")


# ---- a whole case -------------------------------------------------------------------------
def test_case_values_from_borrower_guarantor_and_land_papers():
    r = case_values([(application_bn(), None), (application_en(), None), (guarantor_nid(), "guarantor:1"),
                     (khatian(), None), (mutation(), None), (dakhila(), None)])
    case = _by_key(r["case"])
    assert case["proprietor_name_bn"]["value"] == "মোঃ শফিকুল ইসলাম" and case["proprietor_name_bn"]["status"] == "ok"
    assert case["borrower_name_en"]["value"] == "Md. Shafiqul Islam"  # English name from the English paper
    assert case["father_name"]["status"] == "ok" and "Md. Abdul Jalil" in case["father_name"]["note"]
    assert case["loan_amount"]["value"] == "350000" and case["mobile_no"]["value"] == "01900000001"
    assert case["nid_no"]["value"] == "9990012345" and case["tenure_months"]["value"] == "36"
    assert case["letter_date"]["status"] == "type"  # the officer types it
    assert case["mobile_no"]["from"][0]["filename"] in ("application.png", "application_en.png")
    g = _by_key(r["guarantors"][0]["fields"])
    assert g["guarantor_name_bn"]["value"] == "কামাল হোসেন" and g["guarantor_nid"]["value"] == "9990054321"
    assert g["guarantor_father"]["value"] == "মোঃ ইউসুফ আলী" and g["guarantor_dob"]["value"] == "02.01.1980"
    assert g["guarantor_mobile"]["status"] == "missing"
    t = r["tofsils"][0]
    land = _by_key(t["fields"])
    assert land["land_mouza"]["value"] == "নীলকান্তপুর" and land["land_jl_no"]["value"] == "43"
    assert land["mutation_case_no_date"]["value"] == "842/2025-26, তাং 15.09.2025"
    assert land["dakhila_no_date"]["value"] == "004512, তাং 25.10.2026" and land["dakhila_no_date"]["status"] == "ok"
    assert land["land_deed_no_date"]["value"] == "5678/2025" and land["land_deed_no_date"]["status"] == "check"
    assert land["land_total_area"]["value"] == "0.4100" and land["land_total_area"]["status"] == "computed"
    rows = {row["dag"]: row for row in t["dag_rows"]}
    assert rows["1045"]["row.khatian_brs"] == "217" and rows["1045"]["row.dag_brs"] == "1045"
    assert rows["1045"]["row.mutation_khatian"] == "856" and rows["1045"]["row.area"] == "0.3300"
    assert rows["1047"]["row.land_class"] == "ভিটি" and rows["1047"]["row.area"] == "0.0800"
    assert not rows["1045"]["row.dag_sa"]
    assert any(x["key"] == "letter_date" for x in r["to_type"])


def test_guarantor_is_never_guessed():
    r = case_values([(application_bn(), None), (guarantor_nid(), None)])  # NID not marked as the guarantor's
    case = _by_key(r["case"])
    assert case["nid_no"]["status"] == "conflict"  # two NIDs among the borrower's papers
    g = _by_key(r["guarantors"][0]["fields"])
    assert g["guarantor_name_bn"]["value"] == "কামাল হোসেন" and g["guarantor_nid"]["status"] == "missing"
    assert any("guarantor:1" in w for w in r["warnings"])


def test_conflicting_amounts_and_unsure_readings():
    other = _doc("9" * 32, "sanction.png", ["Sanctioned Amount: 3,00,000"])
    r = case_values([(application_bn(), None), (other, None)])
    amt = _by_key(r["case"])["loan_amount"]
    assert amt["status"] == "conflict" and amt["sure"] <= 50 and amt["others"][0]["value"] == "300000"
    unsure = _doc("8" * 32, "app.png", ["Mobile No: 01900000001"], tiers={0: ConfidenceTier.LOW})
    m = _by_key(case_values([(unsure, None)])["case"])["mobile_no"]
    assert m["value"] == "01900000001" and m["status"] == "check" and m["sure"] < 80


def test_deeds_and_chain_deeds():
    r = case_values([(khatian(), "property:1"), (deed(), "property:1"),
                     (deed("2" * 32, "৩৪৫৬/২০০৫", "২৩/০৮/২০০৫"), "property:1:baya1")])
    land = _by_key(r["tofsils"][0]["fields"])
    assert land["land_deed_no_date"]["value"] == "5678/2025, তাং 19.04.2025"
    assert land["land_baya1_deed_no_date"]["value"] == "3456/2005, তাং 23.08.2005"
    assert land["deed_seller_name"]["value"] == "মোঃ আব্দুল জলিল" and land["deed_buyer_name"]["value"] == "মোঃ শফিকুল ইসলাম"
    assert land["land_baya2_deed_no_date"]["status"] == "missing"


def test_two_land_schedules_stay_apart():
    k2 = _doc("7" * 32, "khatian2.png", ["এস.এ. খতিয়ান", "খতিয়ান নং: 55", "মৌজা: পরীক্ষাপুর",
                                          "দাগ নং শ্রেণি পরিমাণ (একর)", "301 চালা 0.25"])
    r = case_values([(khatian(), "property:1"), (k2, "property:2")])
    t1, t2 = r["tofsils"]
    assert _by_key(t2["fields"])["land_mouza"]["value"] == "পরীক্ষাপুর"
    assert t2["dag_rows"][0]["row.khatian_sa"] == "55" and t2["dag_rows"][0]["row.dag_sa"] == "301"
    assert t2["dag_rows"][0]["row.area"] == "0.2500" and len(t1["dag_rows"]) == 2


def test_dag_table_region_and_khatian_kind():
    d = _doc("6" * 32, "rs.png", ["আর.এস. খতিয়ান নং ১২"], table=[
        ["দাগ নং", "জমির শ্রেণী", "পরিমাণ (শতাংশ)"], ["৫১২", "নাল", "১২.৫০"], ["", "মোট", "১২.৫০"]])
    assert khatian_kind(d) == "sa"
    rows = dag_lines(d)
    assert rows == [{"dag": "512", "land_class": "নাল", "area_text": "১২.৫০", "unit": "decimal", "region": "p0-t0"}]
    assert area_acres(rows[0]["area_text"], rows[0]["unit"])[0] == Decimal("0.125")


def test_total_area_disagreeing_with_the_paper():
    k = _doc("5" * 32, "k.png", ["বি.এস. খতিয়ান", "খতিয়ান নং: ২১৭", "মোট জমি: ৫০ শতাংশ",
                                 "দাগ নং জমির শ্রেণি পরিমাণ (শতাংশ)", "১০৪৫ নাল ৩৩"])
    tot = _by_key(case_values([(k, None)])["tofsils"][0]["fields"])["land_total_area"]
    assert tot["status"] == "conflict" and "0.3300" in tot["note"] and "0.5000" in tot["note"]


def test_roles():
    d = application_bn()
    assert parse_role("guarantor:2", d).n == 2 and parse_role("property:1:baya2", d).deed == "baya2"
    assert parse_role(None, khatian()).role == "property" and parse_role(None, d).role == "borrower"
    with pytest.raises(RoleError):
        parse_role("spouse", d)


# ---- the user's own LoanSuite export --------------------------------------------------------
def loansuite_export() -> bytes:
    """A workbook laid out like LoanSuite's "ফর্ম ও ঘর" export (fictional forms)."""
    wb = openpyxl.Workbook()
    wb.active.title = "নির্দেশনা"
    wb.active.append(["নির্দেশনা"])
    f = wb.create_sheet("ফর্ম")
    f.append(["নং", "ফর্মের নাম", "ধরন (A/B/C)", "কেসের ধরন", "অবস্থা", "ঘর সংখ্যা", "নতুন ফর্মের ফাইল"])
    f.append(["১", "ঋণ প্রস্তাব", "A", "নতুন ঋণ", "চালু", 5, None])
    f.append(["২", "বন্ধকী দলিলের তফসিল", "C", "নতুন ঋণ", "চালু", 3, None])
    g = wb.create_sheet("ঘর")
    g.append(["কী", "বাংলা নাম", "ইংরেজি নাম", "মানের ধরন", "দল", "কোন ফর্মে আছে"])
    g.append(["proprietor_name_bn", "প্রোপ্রাইটরের নাম", "Proprietor name", "লেখা", "ঋণগ্রহীতা", "১"])
    g.append(["f_borrower_nid", "জাতীয় পরিচয়পত্র নং", "", "এনআইডি", "ঋণগ্রহীতা", "১"])
    g.append(["loan_amount", "ঋণের পরিমাণ", "Loan amount", "টাকা", "ঋণ", "১"])
    g.append(["g_nid", "জামিনদারের এনআইডি নং", "Guarantor NID", "এনআইডি", "জামিনদার", ""])
    g.append(["blood_grp", "রক্তের গ্রুপ", "Blood group", "লেখা", "ঋণগ্রহীতা", "১"])
    g.append(["cib_status", "সিআইবি অবস্থা", "CIB status", "বাছাই", "ব্যাংক", "১"])
    g.append(["unused_field", "অব্যবহৃত", "", "লেখা", "অন্যান্য", ""])
    p = wb.create_sheet("বসানো ঘর")
    p.append(["ফর্ম নং", "ফর্মের নাম", "ঘর নং", "ঘর", "ঘরের নাম", "আশেপাশের লেখা", "নতুন ঘর", "সরান",
              "সরালে যা লেখা থাকবে"])
    p.append(["২", "বন্ধকী দলিলের তফসিল", 1, "{{land_deed_no_date}}", "দলিল", "গোপন ব্যাংক লেখা 【 】", None, None, None])
    p.append(["২", "বন্ধকী দলিলের তফসিল", 2, "{{g_nid|bd}}", "জামিনদারের এনআইডি", "…", None, None, None])
    p.append(["২", "বন্ধকী দলিলের তফসিল", 3, "row.dag_brs", "দাগ", "…", None, None, None])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_reading_loansuite_export():
    prof = read_book(loansuite_export(), "LoanSuite_ফর্ম_ও_ঘর.xlsx")
    fields = {f["key"]: f for f in prof["fields"]}
    assert [x["name"] for x in prof["forms"]] == ["ঋণ প্রস্তাব", "বন্ধকী দলিলের তফসিল"]
    assert fields["proprietor_name_bn"]["match"] == "key" and fields["proprietor_name_bn"]["forms"] == ["ঋণ প্রস্তাব"]
    assert fields["f_borrower_nid"]["catalog_key"] == "nid_no" and fields["f_borrower_nid"]["match"] == "name"
    assert fields["g_nid"]["catalog_key"] == "guarantor_nid" and fields["g_nid"]["used"]  # placed on form 2
    assert fields["blood_grp"]["match"] == "label" and fields["blood_grp"]["reads"] == ["blood_group"]
    assert fields["cib_status"]["source"] == "typed" and fields["unused_field"]["used"] is False
    assert "land_deed_no_date" in fields and fields["land_deed_no_date"]["scope"] == "tofsil"
    assert "গোপন" not in str(prof)  # the text around placed fields is not kept
    keys = [f.key for f in profile_fields(prof)]
    assert "unused_field" not in keys and "f_borrower_nid" in keys
    r = case_values([(application_bn(), None), (guarantor_nid(), "guarantor:1")], profile_fields(prof))
    case = _by_key(r["case"])
    assert case["f_borrower_nid"]["value"] == "9990012345" and "mobile_no" not in case  # their keys only
    assert _by_key(r["guarantors"][0]["fields"])["g_nid"]["value"] == "9990054321"


def test_bad_export_files():
    with pytest.raises(SetupError):
        read_book(b"not excel")
    wb = openpyxl.Workbook()
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(SetupError, match="ঘর"):
        read_book(buf.getvalue())
    assert clean_key("{{loan_amount|lakh}}") == "loan_amount" and clean_key("father_name~ের") == "father_name"
    assert clean_key("দুই শব্দ") == "" and parse_numbers("১, ২, ৫-৭") == [1, 2, 5, 6, 7]


def test_workbooks():
    r = case_values([(application_bn(), None), (khatian(), None), (mutation(), None)])
    wb = openpyxl.load_workbook(io.BytesIO(values_workbook(r, "test")))
    assert wb.sheetnames == ["নির্দেশনা", "ঘরের মান", "দাগ", "হাতে লিখুন"]
    vals = {row[1]: row for row in wb["ঘরের মান"].iter_rows(min_row=2, values_only=True)}
    assert vals["loan_amount"][3] == "350000" and vals["loan_amount"][5] == "ঠিক আছে"
    dag = list(wb["দাগ"].iter_rows(values_only=True))
    assert dag[0][1:8] == ("এসএ/আরএস খতিয়ান", "বিআরএস খতিয়ান", "নামজারি খতিয়ান", "এসএ/আরএস দাগ", "বিআরএস দাগ",
                           "জমির শ্রেণী", "জমির পরিমাণ (একর)")
    assert dag[1][2] == "217" and dag[1][3] == "856" and dag[1][7] == "0.3300"
    fl = openpyxl.load_workbook(io.BytesIO(field_list_workbook()))
    assert fl["ঘর"].max_row == len(catalog.FIELDS) + 1


# ---- API --------------------------------------------------------------------------------------
@pytest.fixture
def client(settings):
    app = create_app(settings, registry=ProviderRegistry())
    with TestClient(app) as c:
        for d in (application_bn(), guarantor_nid(), khatian(), mutation()):
            app.state.storage.save_result(d)
        yield c


def test_api(client, settings):
    f = client.get("/loansuite/fields").json()
    assert f["setup"] is None and any(x["key"] == "row.dag_brs" for x in f["fields"])
    assert client.get("/loansuite/fields.xlsx").status_code == 200
    body = {"documents": [{"document_id": "a" * 32}, {"document_id": "c" * 32, "role": "guarantor:1"},
                          {"document_id": "d" * 32}, {"document_id": "e" * 32}]}
    v = client.post("/loansuite/values", json=body).json()
    assert _by_key(v["case"])["loan_amount"]["value"] == "350000" and v["tofsils"][0]["dag_rows"]
    x = client.post("/loansuite/values.xlsx", json=body)
    assert x.status_code == 200 and "ঘরের মান" in openpyxl.load_workbook(io.BytesIO(x.content)).sheetnames
    assert client.post("/loansuite/values", json={"documents": []}).status_code == 400
    bad_role = {"documents": [{"document_id": "a" * 32, "role": "friend"}]}
    assert client.post("/loansuite/values", json=bad_role).status_code == 400
    s = client.post("/loansuite/setup", files={"file": ("LoanSuite_ফর্ম_ও_ঘর.xlsx", loansuite_export())}).json()
    assert s["setup"]["used"] == 8 and s["setup"]["forms"] == 2
    assert ProfileStore(settings.data_dir / "_loansuite").get()["source_file"] == "LoanSuite_ফর্ম_ও_ঘর.xlsx"
    mine = client.post("/loansuite/values", json=body).json()
    assert "f_borrower_nid" in _by_key(mine["case"]) and mine["fields_from"] == "your LoanSuite export"
    assert client.post("/loansuite/setup", files={"file": ("x.xlsx", b"junk")}).status_code == 400
    assert client.delete("/loansuite/setup").json() == {"setup": None}
    assert client.get("/loansuite/fields").json()["setup"] is None
