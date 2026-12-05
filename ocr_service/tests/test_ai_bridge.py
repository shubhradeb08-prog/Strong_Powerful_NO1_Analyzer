"""AI bridge: prompts, reading pasted answers, comparing them, accepting only what the person chose."""
import pytest
from fastapi.testclient import TestClient

from ocr_service import ai_bridge as br
from ocr_service.api.app import create_app
from ocr_service.providers.registry import ProviderRegistry
from ocr_service.tests.test_loan import _doc

CARD = ["গণপ্রজাতন্ত্রী বাংলাদেশ সরকার", "জাতীয় পরিচয় পত্র", "নাম: করিম হাসন", "Name: KARIM HASAN",
        "পিতা: মোঃ আব্দুল মালেক", "মতাঃব রহিমা বেগম", "Date of Birth: 05 Mar 1990", "ID NO: 1234567B90"]
ID = "f" * 32

GEMINI = '''Here is the data:
```json
{"name_bn": "করিম হাসান", "name": "KARIM HASAN", "father": "মোঃ আব্দুল মালেক", "mother": "রহিমা বেগম",
 "spouse": null, "date_of_birth": "05 Mar 1990", "nid": "1234567890", "unsure": [],}
```'''
CHATGPT = """**Name (Bangla):** করিম হাসান
Name: KARIM HASAN
পিতা: মোঃ আব্দুল মালেক
মাতা: রহিমা বেগম
Date of Birth: 05 Mar 1990
ID NO: 1234567890"""
GROK = '{"name_bn": "করিম হাসেম", "name": "KARIM HASAN", "nid": "123456789", "mother": "রহিমা বেগম"}'


def test_prompt_asks_for_exact_json_and_no_guessing():
    d = _doc(ID, "card.jpg", CARD)
    p = br.build_prompt(d, "perplexity")
    assert "National ID" in p and '"name_bn"' in p and '"nid"' in p and "[?]" in p
    assert "Do not guess" in p and "Do not search the web" in p
    assert "Do not search" not in br.build_prompt(d, "gemini")


def test_answers_in_json_or_plain_lines_are_read():
    keys = br.NID_KEYS
    a = br.parse_answer(GEMINI, keys)
    assert a["how"] == "json" and a["fields"]["name_bn"] == "করিম হাসান" and a["fields"]["spouse"] is None
    b = br.parse_answer(CHATGPT, keys)
    assert b["how"] == "lines" and b["fields"]["mother"] == "রহিমা বেগম" and b["fields"]["nid"] == "1234567890"
    assert b["fields"]["name_bn"] == "করিম হাসান"


def test_compare_prefers_agreement_and_format_checks():
    d = _doc(ID, "card.jpg", CARD)
    ans = [br.new_answer("gemini", GEMINI, br.NID_KEYS), br.new_answer("grok", GROK, br.NID_KEYS)]
    rows = {r["key"]: r for r in br.compare(d, ans)["rows"]}
    assert rows["nid"]["chosen"] == "1234567890"  # 9 digits from Grok fails the ID check
    # one AI each: the spelling that matches the English name and the app's suggestion leads, but is not "agreed"
    assert rows["name_bn"]["chosen"] == "করিম হাসান" and rows["name_bn"]["status"] == "single"
    assert "matches the English name" in rows["name_bn"]["why"]
    ans.append(br.new_answer("chatgpt", CHATGPT, br.NID_KEYS))
    rows = {r["key"]: r for r in br.compare(d, ans)["rows"]}
    assert rows["name_bn"]["chosen"] == "করিম হাসান" and rows["name_bn"]["status"] == "agreed"
    assert "2 of 3" in rows["name_bn"]["why"]
    assert rows["mother"]["chosen"] == "রহিমা বেগম" and rows["mother"]["status"] == "agreed"


@pytest.fixture
def client(settings):
    app = create_app(settings, registry=ProviderRegistry())
    with TestClient(app) as c:
        app.state.storage.save_result(_doc(ID, "card.jpg", CARD))
        yield c


def test_api_adds_answers_compares_and_applies_only_accepted_values(client):
    r = client.get(f"/documents/{ID}/ai-bridge?ai=chatgpt").json()
    assert r["id_card"] and '"father"' in r["prompt"] and len(r["sites"]) == 5 and r["answers"] == []
    assert client.post(f"/documents/{ID}/ai-bridge/answers", json={"ai": "claude", "text": "sorry, I can't"}
                       ).status_code == 400
    client.post(f"/documents/{ID}/ai-bridge/answers", json={"ai": "gemini", "text": GEMINI})
    r = client.post(f"/documents/{ID}/ai-bridge/answers", json={"ai": "chatgpt", "text": CHATGPT}).json()
    assert len(r["answers"]) == 2
    doc = client.get(f"/documents/{ID}/result").json()
    assert next(f for f in doc["fields"] if f["key"] == "name_bn")["value"] == "করিম হাসন"  # nothing applied yet
    chosen = {x["key"]: x["chosen"] for x in r["rows"] if x["chosen"]}
    r = client.post(f"/documents/{ID}/ai-bridge/accept", json={"values": {"name_bn": chosen["name_bn"],
                                                                          "nid": chosen["nid"]}}).json()
    assert sorted(r["updated"]) == ["name_bn", "nid"]
    doc = client.get(f"/documents/{ID}/result").json()
    f = {x["key"]: x for x in doc["fields"] if x["key"]}
    assert f["name_bn"]["value"] == "করিম হাসান" and f["name_bn"]["human_verified"]
    assert f["nid"]["value"] == "1234567890"
    assert "Gemini" in doc["corrections"][-1]["note"]
    gid = r["answers"][0]["id"]
    assert len(client.delete(f"/documents/{ID}/ai-bridge/answers/{gid}").json()["answers"]) == 1


def test_values_set_by_the_person_survive_reading_again():
    from ocr_service.pipeline import restore_kept_fields

    d = _doc(ID, "card.jpg", CARD)  # a fresh reading: the misread name again
    d.metadata["keep_fields"] = [{"key": "name_bn", "value": "করিম হাসান", "label": "নাম", "page_index": 0},
                                 {"key": "spouse", "value": "রহিমা বেগম", "label": "স্বামী", "page_index": 0}]
    restore_kept_fields(d)
    f = {x.key: x for x in d.fields if x.key}
    assert f["name_bn"].value == "করিম হাসান" and f["name_bn"].human_verified
    line = next(r for r in d.pages[0].regions if r.id == f["name_bn"].value_region_id)
    assert line.text == "নাম: করিম হাসান"
    assert f["spouse"].value == "রহিমা বেগম" and f["spouse"].human_verified
    assert "keep_fields" not in d.metadata


def test_reprocess_request_carries_the_saved_values(client):
    client.post(f"/documents/{ID}/ai-bridge/answers", json={"ai": "gemini", "text": GEMINI})
    client.post(f"/documents/{ID}/ai-bridge/accept", json={"values": {"name_bn": "করিম হাসান"}})
    app = client.app
    captured = {}

    def submit(job_id, result, *a, **k):
        captured["r"] = result
        return type("J", (), {"job_id": job_id})()

    app.state.jobs.submit = submit
    app.state.storage.resolve_ref = lambda ref: type("P", (), {"read_bytes": lambda self: b"\x89PNG"})()
    import ocr_service.api.app as appmod
    appmod_validate = appmod.validate_upload
    appmod.validate_upload = lambda data, settings: None
    try:
        r = client.post(f"/documents/{ID}/reprocess", json={})
    finally:
        appmod.validate_upload = appmod_validate
    assert r.status_code == 202, r.text
    kept = captured["r"].metadata["keep_fields"]
    assert {"key": "name_bn", "value": "করিম হাসান"}.items() <= kept[0].items()
    assert captured["r"].metadata["ai_answers"]
