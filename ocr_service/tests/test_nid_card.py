"""NID card printed text, the back (address, issue date), signature marks and NID file names.
Fictional text only."""
from ocr_service.domain.models import TextCandidate
from ocr_service.forms.nid import refine
from ocr_service.forms.nid_card import card_side, match_printed, read_issue_date, tidy_address_line
from ocr_service.naming import suggest_name
from ocr_service.vault.taxonomy import BUILTIN_CATEGORIES as C
from ocr_service.tests.test_loan import _doc

# what a worn photocopy of the back might read as (address is fictional)
BACK = [
    "এই কার্ট essere বালান es fe) 3 rr? we",
    "কোথাও পা ow গে নিকট CTS wn জমা দরবার জন্য অনুরোধ করা৷ হলো।",
    "ঠিকানা: বাসা হোন্ডিং: ১২ করিম মঞ্জিল; ২য় তলা,",
    "are কলেজ রোড, ডাকঘর: ময়মনসিংহ",
    "২২০০, ময়মনসিংহ সদরময়মনসিংহ সিটি কপোরেশন",
    "প্রদানকারী কর্তপক্ষের শবাক্ষর ` প্রদানের তারিব: ১৪০০৫ ২০০৮",
]
FRONT = ["গণপ্রজাতন্ত্রী রাংলাদেশ সরকার", "Government of the People's Republic of Bangladesh",
         "NATIONALI@' CARU) / জাতীয় পরিচয় পত", "নাম: করিম হাসান", "Name: KARIM HASAN", "পিতা: মোঃ আব্দুল মালেক",
         "মাতা: রহিমা বেগম", "য দচক Dateof Birth: 05 Mar 1990", "ID NO: 1234567890"]


def run(lines, cands=None):
    d = _doc("e" * 32, "card.jpeg", lines)
    for i, cs in (cands or {}).items():
        d.pages[0].regions[i].candidates = [TextCandidate(text=c) for c in cs]
    d.fields += refine(d.pages[0], d.fields)
    return d, d.pages[0].regions


def test_issue_date_without_slashes():
    assert read_issue_date("প্রদানের তারিখ: ২২০০৩ ২০০৮") == ("22/03/2008", 'A slash was read as "0" and another was not read.')
    assert read_issue_date("প্রদানের তারিখ: ২২/০৩/২০০৮")[0] == "22/03/2008"
    assert read_issue_date("প্রদানের তারিখ: 22032008")[0] == "22/03/2008"
    assert read_issue_date("প্রদানের তারিখ: ৯৯৯৯ ২০০৮") is None  # no real date: no guess


def test_printed_text_is_matched():
    assert match_printed("[প্রদানকারী কর্তপক্ষের", ["প্রদানকারী কর্তৃপক্ষের স্বাক্ষর"])[0] == "প্রদানকারী কর্তৃপক্ষের"
    assert match_printed("নাম: করিম হাসান", ["গণপ্রজাতন্ত্রী বাংলাদেশ সরকার"]) is None


def test_address_words():
    fixed, changed = tidy_address_line("বাসা হোন্ডিং: ১২ করিম মঞ্জিল")
    assert fixed.startswith("বাসা/হোল্ডিং: ১২") and changed
    fixed, _ = tidy_address_line("ময়মনসিংহ সদরময়মনসিংহ সিটি কপোরেশন")
    assert fixed == "ময়মনসিংহ সদর ময়মনসিংহ সিটি কর্পোরেশন"


def test_back_of_the_card():
    d, regs = run(BACK)
    assert card_side(d.pages[0], d.fields) == "back"
    assert regs[0].suggestion.value.startswith("এই কার্ডটি গণপ্রজাতন্ত্রী বাংলাদেশ সরকারের সম্পত্তি।")
    assert regs[1].suggestion.value.startswith("কোথাও পাওয়া গেলে নিকটস্থ পোস্ট অফিসে")
    assert regs[0].text.startswith("এই কার্ট")  # what was read stays until the person accepts
    assert regs[2].suggestion.value.startswith("ঠিকানা: বাসা/হোল্ডিং:")
    assert regs[3].suggestion.value == "গ্রাম/রাস্তা: কলেজ রোড, ডাকঘর: ময়মনসিংহ"
    assert "ময়মনসিংহ সদর ময়মনসিংহ সিটি কর্পোরেশন" in regs[4].suggestion.value
    assert regs[5].suggestion.value.endswith("প্রদানের তারিখ: ১৪/০৫/২০০৮")
    f = {x.key: x for x in d.fields}
    assert f["address"].value.startswith("বাসা হোন্ডিং: ১২") and "কলেজ রোড" in f["address"].value
    assert f["date"].value == "১৪০০৫ ২০০৮" and f["date"].suggestion.value == "14/05/2008"
    assert len([x for x in d.fields if x.key in (None, "address")]) == 1  # no stray "ডাকঘর" field
    n = suggest_name(d, C)
    assert n["name"] == "NID back - ময়মনসিংহ - issued 14-05-2008.jpeg" and n["kind"] == "nid_back"


def test_front_of_the_card():
    d, regs = run(FRONT, {7: ["দদচন", "য দচক Date of Birth: 05 Mar 1990", "দ্বর Date of Birth: 05 Mar 1990"]})
    assert regs[0].suggestion.value == "গণপ্রজাতন্ত্রী বাংলাদেশ সরকার"
    dob = regs[7]
    assert dob.suggestion.value == "Dateof Birth: 05 Mar 1990" and dob.suggestion.source == "signature_marks"
    assert dob.candidates == []  # the marks read in other ways, and repeats of the suggestion, are dropped
    assert regs[3].suggestion is None  # name lines are fields, not printed text
    n = suggest_name(d, C)
    assert n["name"] == "NID - KARIM HASAN - 1234567890.jpeg" and n["kind"] == "nid_front"


def test_other_documents_keep_their_names():
    d, regs = run(["Loan Application", "Applicant Name: Karim Hasan", "Date: 04/12/2026"])
    assert all(r.suggestion is None for r in regs)
    assert not suggest_name(d, C)["name"].startswith("NID")


def test_using_a_line_suggestion_updates_the_address_field(settings):
    from fastapi.testclient import TestClient

    from ocr_service.api.app import create_app
    from ocr_service.providers.registry import ProviderRegistry

    app = create_app(settings, registry=ProviderRegistry())
    with TestClient(app) as c:
        d, regs = run(BACK)
        d.metadata["fields_version"] = None
        app.state.storage.save_result(d)
        doc = c.get("/documents/" + "e" * 32 + "/result").json()
        line = next(r for r in doc["pages"][0]["regions"] if r["id"] == "p0-o0003")
        assert line["suggestion"]["value"] == "গ্রাম/রাস্তা: কলেজ রোড, ডাকঘর: ময়মনসিংহ"
        r = c.post("/documents/" + "e" * 32 + "/corrections",
                   json={"region_id": "p0-o0003", "new_text": line["suggestion"]["value"]})
        assert r.status_code == 200, r.text
        doc = c.get("/documents/" + "e" * 32 + "/result").json()
        addr = next(f for f in doc["fields"] if f["key"] == "address")
        assert "গ্রাম/রাস্তা: কলেজ রোড" in addr["value"]
        line = next(r for r in doc["pages"][0]["regions"] if r["id"] == "p0-o0003")
        assert line["human_verified"] and line["suggestion"] is None
