"""NID-aware reading: card layout finds misread name lines; name spellings are suggested, never applied."""
import pytest
from fastapi.testclient import TestClient

from ocr_service.api.app import create_app
from ocr_service.domain.models import TextCandidate
from ocr_service.forms.nid import distance, is_nid, nearest_name_word, refine
from ocr_service.providers.registry import ProviderRegistry
from ocr_service.tests.test_loan import _doc


def card(lines, doc_id="c" * 32):
    d = _doc(doc_id, "card.png", lines)
    d.fields += refine(d.pages[0], d.fields)
    return d, {f.key: f for f in d.fields if f.key}


CARD = ["গণপ্রজাতন্ত্রী বাংলাদেশ সরকার", "জাতীয় পরিচয় পত্র", "নাম: করিম হাসন", "Name: KARIM HASAN",
        "পিতা: মোঃ আব্দুল মালেক", "মতাঃব রহিমা বেগম", "Date of Birth: 05 Mar 1990", "ID NO: 1234567890"]


def test_name_words():
    assert distance("আহযদ", "আহমদ") == 0.5  # ম/য: a common mix-up counts half
    assert distance("আহকদ", "আহমদ") == 1
    assert nearest_name_word("আহযদ") == "আহমদ"
    assert nearest_name_word("রাজ্জক") == "রাজ্জাক"
    assert nearest_name_word("AHMAO") == "AHMAD"
    assert nearest_name_word("আহমদ") is None  # already a name word
    assert nearest_name_word("বাংলাদেশ") is None  # not near any name word


def test_card_layout_finds_the_misread_mother_line_and_suggests_spellings():
    d, f = card(CARD)
    assert is_nid(d.pages[0], d.fields)
    m = f["mother"]
    assert m.value == "রহিমা বেগম" and m.label == "মাতা"
    assert any("NID card layout" in w and "মতাঃব" in w for w in m.warnings)
    assert m.suggestion is None  # every word is a common name
    bn = f["name_bn"]
    assert bn.value == "করিম হাসন"  # what was read stays
    assert bn.suggestion.value == "করিম হাসান" and bn.suggestion.source == "english_name"
    assert f["father"].suggestion is None


def test_spelling_from_the_name_list_and_from_another_reading():
    d, f = card(["জাতীয় পরিচয় পত্র", "নাম: রহিম", "Name: RAHIM", "পিতা: মোঃ আব্দুর রাজ্জক",
                 "মাতা: ডাহান বেগম", "Date of Birth: 05 Mar 1990", "ID NO: 1234567890"])
    assert f["father"].suggestion.value == "মোঃ আব্দুর রাজ্জাক" and f["father"].suggestion.source == "name_list"
    assert f["mother"].suggestion.value == "জাহান বেগম"
    d2 = _doc("d" * 32, "card.png", ["জাতীয় পরিচয় পত্র", "Name: RAHIM", "পিতা: মোঃ আব্দুল মালেক",
                                     "মাতা: নুর ডাহান", "Date of Birth: 05 Mar 1990", "ID NO: 1234567890"])
    line = next(r for r in d2.pages[0].regions if r.text.startswith("মাতা"))
    line.candidates = [TextCandidate(text="মাতা: নুর জাহান")]
    d2.fields += refine(d2.pages[0], d2.fields)
    mother = next(x for x in d2.fields if x.key == "mother")
    assert mother.suggestion.value == "নুর জাহান" and mother.suggestion.source == "other_reading"


def test_no_guessing_outside_an_id_card_or_with_two_lines_in_the_gap():
    d, f = card(["Loan Application", "Name: KARIM HASAN", "Something else here", "Date of Birth: 05 Mar 1990"])
    assert "mother" not in f
    lines = list(CARD)
    lines.insert(6, "নুর জাহান খাতুন")  # two unlabelled lines between father and date of birth
    d, f = card(lines)
    assert "mother" not in f


@pytest.fixture
def client(settings):
    app = create_app(settings, registry=ProviderRegistry())
    with TestClient(app) as c:
        d, _ = card(CARD)
        app.state.storage.save_result(d)
        yield c


def test_api_accepts_suggestion_or_typed_value(client):
    doc = client.get("/documents/" + "c" * 32 + "/result").json()
    bn = next(f for f in doc["fields"] if f["key"] == "name_bn")
    assert bn["suggestion"]["value"] == "করিম হাসান"
    r = client.post(f"/documents/{'c' * 32}/fields/{bn['id']}/value", json={})
    assert r.status_code == 200 and r.json()["field"]["value"] == "করিম হাসান"
    doc = client.get("/documents/" + "c" * 32 + "/result").json()
    bn = next(f for f in doc["fields"] if f["key"] == "name_bn")
    assert bn["human_verified"] and bn["suggestion"] is None and bn["tier"] == "high"
    region = next(r for p in doc["pages"] for r in p["regions"] if r["id"] == bn["value_region_id"])
    assert region["text"] == "নাম: করিম হাসান"
    assert doc["corrections"][-1]["previous_text"] == "নাম: করিম হাসন"
    mother = next(f for f in doc["fields"] if f["key"] == "mother")
    r = client.post(f"/documents/{'c' * 32}/fields/{mother['id']}/value", json={"value": "রহিমা বেগম"})
    region = next(x for p in client.get("/documents/" + "c" * 32 + "/result").json()["pages"]
                  for x in p["regions"] if x["id"] == mother["value_region_id"])
    assert region["text"] == "মাতা: রহিমা বেগম"  # the misread label is fixed too
    nid = next(f for f in doc["fields"] if f["key"] == "nid")
    assert client.post(f"/documents/{'c' * 32}/fields/{nid['id']}/value", json={}).status_code == 400
    assert client.post(f"/documents/{'c' * 32}/fields/nope/value", json={}).status_code == 404


def test_badly_worn_names_are_suggested_from_the_english_name_and_split_words():
    from ocr_service.forms.fields import match_label
    from ocr_service.forms.nid import split_joined, suggest_date

    # labels misread on worn cards are still recognised
    assert match_label("যাতা")[0] == "mother" and match_label("IDNQ")[0] == "nid"
    # two name words read as one
    assert split_joined("KARIMHASAM") == ["KARIM", "HASAN"]
    assert split_joined("রহিমাবেগম") == ["রহিমা", "বেগম"]
    assert split_joined("বাংলাদেশ") is None
    d, f = card(["গণপ্রজাতন্ত্রী বাংলাদেশ সরকার", "জাতীয় পরিচয় পত্র", "নাম: কগিতপ হাসন", "Name: KARIMHASAM",
                 "পিতা: মৃত আব্দুল মালেক", "যাতা: রহিমাবেগম", "Date of Birth: 05 Mar 1990", "IDNQ: 1234567890"])
    assert f["name"].suggestion.value == "KARIM HASAN"
    # the Bengali name is far from any name word, but the (corrected) English name says what it is
    assert f["name_bn"].value == "কগিতপ হাসন"
    assert f["name_bn"].suggestion.value == "করিম হাসান" and f["name_bn"].suggestion.source == "english_name"
    assert f["mother"].suggestion.value == "রহিমা বেগম"
    assert f["father"].suggestion is None  # মৃত (late) and the rest are known words
    assert f["nid"].value == "1234567890"
    # a month one letter off, only when one month fits; or another reading of the line
    assert suggest_date("05 Mor 1990", []).value == "05 Mar 1990"
    assert suggest_date("15 Jur 1976", []).value == "15 Jun 1976"  # r and n are confused in print, r and l are not
    assert suggest_date("15 Jud 1976", []) is None  # Jun or Jul: not guessed
    assert suggest_date("15 Jur 1976", ["Date of Birth: 15 Jun 1976"]).value == "15 Jun 1976"


def test_english_name_never_overrides_a_different_real_bengali_name():
    from ocr_service.forms.nid import _from_english

    assert _from_english("রহিমা বেগম", "KARIM HASAN") is None


def test_common_letter_mixups_and_a_more_confident_number_reading():
    from ocr_service.forms.nid import suggest_number

    assert nearest_name_word("মশিত") == "মফিজ"  # ফ/শ and জ/ত are common mix-ups on worn cards
    assert nearest_name_word("সাহেবা") == "সাহেরা"
    cands = [TextCandidate(text="ID NO: 1234567899", confidence=0.75, provider_id="easyocr_local"),
             TextCandidate(text="ID NO: 9999999999", confidence=0.9, provider_id="easyocr_local")]
    s = suggest_number("1234567890", 0.47, cands, "nid")
    assert s.value == "1234567899" and "1 digit" in s.reason  # 9999999999 differs too much to be a misread digit
    assert suggest_number("1234567890", 0.8, cands[:1], "nid") is None  # not more confident


def test_documents_read_by_an_older_version_get_the_newer_suggestions_on_opening(settings):
    from ocr_service.version import FIELDS_VERSION, VERSION

    app = create_app(settings, registry=ProviderRegistry())
    with TestClient(app) as c:
        d = _doc("e" * 32, "card.png", CARD)  # fields as an old version found them: no layout, no suggestions
        mine = next(f for f in d.fields if f.key == "father")
        mine.value, mine.human_verified = "মোঃ আব্দুল মালেক (checked)", True
        app.state.storage.save_result(d)
        doc = c.get("/documents/" + "e" * 32 + "/result").json()
        f = {x["key"]: x for x in doc["fields"] if x["key"]}
        assert f["name_bn"]["suggestion"]["value"] == "করিম হাসান"
        assert f["mother"]["value"] == "রহিমা বেগম"  # found by the card layout, added on opening
        assert f["father"]["value"] == "মোঃ আব্দুল মালেক (checked)" and f["father"]["human_verified"]
        assert doc["metadata"]["fields_version"] == FIELDS_VERSION and doc["metadata"]["fields_refreshed"]
        assert app.state.storage.load_result("e" * 32).metadata.get("fields_version") is None  # nothing saved
        assert c.get("/health").json()["version"] == VERSION
