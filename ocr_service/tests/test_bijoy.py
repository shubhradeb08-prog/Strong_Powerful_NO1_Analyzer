"""SutonnyMJ (Bijoy) <-> Unicode Bengali: conversion, reading MJ Word files, filling MJ forms, Word export."""
import io
import unicodedata

import docx
import openpyxl
from openpyxl.styles import Font

from ocr_service.docx.reader import extract_docx
from ocr_service.forms.bn_names import NAME_WORDS
from ocr_service.loan.fill import fill_docx, fill_xlsx
from ocr_service.text.bijoy import bijoy_to_unicode, is_bijoy_font, looks_like_bijoy, unicode_to_bijoy

N = lambda s: unicodedata.normalize("NFC", s)  # noqa: E731

KNOWN = [  # widely known Bijoy spellings
    ("Avwg evsjvq Mvb MvB", "আমি বাংলায় গান গাই"), ("evsjv‡`k", "বাংলাদেশ"),
    ("MYcÖRvZš¿x evsjv‡`k miKvi", "গণপ্রজাতন্ত্রী বাংলাদেশ সরকার"), ("e¨vsK", "ব্যাংক"),
    ("‡gvt Avãyj Kwig", "মোঃ আব্দুল করিম"), ("Kg©x", "কর্মী"), ("a‡g©", "ধর্মে"), ("cÖwZôvb", "প্রতিষ্ঠান"),
    ("wkÿv", "শিক্ষা"), ("¯^vÿi", "স্বাক্ষর"), ("FY", "ঋণ"), ("Kvh©vjq", "কার্যালয়"), ("e¨e¯’vcbv", "ব্যবস্থাপনা"),
    ("‡KŠkj", "কৌশল"), ("Pvu`", "চাঁদ"), ("cÖKí", "প্রকল্প"), ("RvZxq cwiPq cÎ", "জাতীয় পরিচয় পত্র"),
    ("wKw¯—", "কিস্তি"), ("Kwig nvmvb", "করিম হাসান"),
]


def test_known_spellings_both_ways():
    for b, u in KNOWN:
        assert bijoy_to_unicode(b) == N(u), b
        assert unicode_to_bijoy(u) == b, u


def test_round_trip_names_and_bank_words():
    words = list(NAME_WORDS) + ("ঋণ আবেদন জামানত সুদের হার মাসিক আয় ঠিকানা স্থায়ী বর্তমান গ্রাম ডাকঘর উপজেলা জেলা "
                                "উদ্দেশ্য কৃষি ক্ষুদ্র শিল্প কর্মকর্তা দ্রব্য সঞ্চয় হিসাব সুপারিশ ঝুঁকি মূল্যায়ন সম্পত্তি "
                                "দলিল মৌজা রেজিস্ট্রেশন বন্ধক চুক্তি যোগ্যতা স্নাতক চট্টগ্রাম ময়মনসিংহ উজ্জ্বল "
                                "সূক্ষ্ম আর্থিক নির্বাহী").split()
    bad = [w for w in words if bijoy_to_unicode(unicode_to_bijoy(w)) != N(w)]
    assert not bad


def test_mixed_text_and_fonts():
    assert unicode_to_bijoy("নাম: Karim ১২৩") == "bvg: Karim 123"
    assert is_bijoy_font("SutonnyMJ") and is_bijoy_font("SutonnyOMJ") and is_bijoy_font("AdorshoLipi MJ")
    assert not is_bijoy_font("Nikosh") and not is_bijoy_font("Arial") and not is_bijoy_font(None)
    assert looks_like_bijoy("Kwig nvmvb, wcZv: Avãyj ingvb") and not looks_like_bijoy("Loan application form")
    assert not looks_like_bijoy("করিম হাসান")


def _mj(run):
    run.font.name = "SutonnyMJ"


def test_reading_a_sutonnymj_word_file():
    d = docx.Document()
    p = d.add_paragraph()
    _mj(p.add_run("FY Av‡e`b: "))
    p.add_run("Loan application")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text = "Kwig nvmvb"
    _mj(t.cell(0, 0).paragraphs[0].runs[0])
    t.cell(0, 1).text = "Dhaka"
    buf = io.BytesIO()
    d.save(buf)
    regions, issues, meta = extract_docx(buf.getvalue(), "x")
    assert [r.text for r in regions] == ["ঋণ আবেদন: Loan application", "করিম হাসান\tDhaka"]
    assert "bijoy_converted" in [i.code for i in issues] and meta["bijoy_runs"] == 2


def test_filling_a_sutonnymj_form():
    values = {"father": "আব্দুল করিম", "name_bn": "রহিমা বেগম", "name": "RAHIMA BEGUM"}
    d = docx.Document()
    _mj(d.add_paragraph().add_run(unicode_to_bijoy("পিতার নাম") + ": ............"))
    d.add_paragraph().add_run("Name: ............").font.name = "Arial"
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text = unicode_to_bijoy("নাম")
    _mj(t.cell(0, 0).paragraphs[0].runs[0])
    style = d.styles.add_style("MJ", 1)
    style.font.name = "SutonnyMJ"
    t.cell(0, 1).paragraphs[0].style = style
    buf = io.BytesIO()
    d.save(buf)
    out, rep = fill_docx(buf.getvalue(), values)
    d2 = docx.Document(io.BytesIO(out))
    assert bijoy_to_unicode(d2.paragraphs[0].text) == "পিতার নাম: আব্দুল করিম"
    assert d2.paragraphs[1].text == "Name: RAHIMA BEGUM"  # an Arial spot keeps Unicode / English
    assert bijoy_to_unicode(d2.tables[0].cell(0, 1).text) == "রহিমা বেগম"
    assert any(f["spot"] == "নাম" for f in rep.filled)
    assert any("SutonnyMJ" in w for w in rep.warnings)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = unicode_to_bijoy("নাম")
    ws["A1"].font = Font(name="SutonnyMJ")
    ws["B1"].font = Font(name="SutonnyMJ")
    buf = io.BytesIO()
    wb.save(buf)
    out, rep = fill_xlsx(buf.getvalue(), values)
    assert openpyxl.load_workbook(io.BytesIO(out)).active["B1"].value == unicode_to_bijoy("রহিমা বেগম")


def test_word_export_in_sutonnymj(client_and_doc=None):
    from ocr_service.domain.models import (BBox, ConfidenceTier, DocumentResult, Page, Region, RegionSource)
    from ocr_service.export.rich import to_docx

    reg = Region(id="r0", page_index=0, bbox=BBox(x0=0, y0=0, x1=1, y1=0.1), text="নাম: করিম হাসান (Karim)",
                 confidence=0.95, source=RegionSource.PROVIDER, tier=ConfidenceTier.HIGH)
    res = DocumentResult(document_id="d", filename="a.png", media_type="image/png", size_bytes=1, sha256="0",
                         original_ref="", pages=[Page(index=0, width_px=10, height_px=10, regions=[reg])])
    d = docx.Document(io.BytesIO(to_docx(res, "sutonnymj")))
    p = next(p for p in d.paragraphs if "Karim" in p.text)
    fonts = [(r.text, r.font.name) for r in p.runs]
    assert ("bvg", "SutonnyMJ") in fonts and (" (Karim)", "Times New Roman") in fonts
    assert any(t == "Kwig nvmvb" and f == "SutonnyMJ" for t, f in fonts)
    d = docx.Document(io.BytesIO(to_docx(res)))
    assert any("নাম: করিম হাসান" in p.text for p in d.paragraphs)
