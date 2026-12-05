"""Documents vault: categories with guidance, entries with versions, suggestions, due dates, Excel index."""
import io
from datetime import date, timedelta

import openpyxl
import pytest
from fastapi.testclient import TestClient

from ocr_service.api.app import create_app
from ocr_service.providers.registry import ProviderRegistry
from ocr_service.tests.test_loan import _doc, application_doc, nid_doc
from ocr_service.vault.index import due_state, find, index_workbook
from ocr_service.vault.store import EntryIn, SubcategoryIn, VaultError, VaultStore
from ocr_service.vault.suggest import suggest
from ocr_service.vault.taxonomy import BUILTIN_CATEGORIES


def test_every_builtin_subcategory_has_guidance_and_unique_ids():
    cats = {c["id"] for c in BUILTIN_CATEGORIES}
    assert len(cats) == len(BUILTIN_CATEGORIES)
    for c in BUILTIN_CATEGORIES:
        ids = [s["id"] for s in c["subcategories"]]
        assert len(ids) == len(set(ids)) and c["name_bn"]
        for s in c["subcategories"]:
            assert s["how"] and s["when"] and s["name_bn"]
            if c["id"] != "other":
                assert s["topics"] and s["keywords"]


def test_entries_are_versioned_and_validated(tmp_path):
    v = VaultStore(tmp_path)
    e = v.create(EntryIn(title="  NID   - Karim ", category="identity", subcategory="nid", document_id="a" * 32,
                         topics=["NID number", "nid number", "Father"], tags=["Karim"]))
    assert e["title"] == "NID - Karim" and e["topics"] == ["NID number", "Father"] and e["version"] == 1
    e2 = v.update(e["id"], EntryIn(title="NID card", category="identity", subcategory="nid", notes="line 1\nline 2"))
    assert e2["version"] == 2 and e2["created_at"] == e["created_at"] and e2["notes"] == "line 1\nline 2"
    assert [h["title"] for h in v.history(e["id"])] == ["NID card", "NID - Karim"]
    assert v.get(e["id"])["title"] == "NID card"
    with pytest.raises(VaultError):
        v.create(EntryIn(category="identity", subcategory="nope"))
    with pytest.raises(VaultError):
        v.get("../../etc")
    blank = v.create(EntryIn(category="loan", subcategory="guarantee"))
    assert blank["title"] == "Guarantee" and blank["document_id"] is None
    v.delete(blank["id"])
    assert [x["id"] for x in v.entries()] == [e["id"]]


def test_own_subcategories_never_overwrite_and_cannot_be_deleted_while_used(tmp_path):
    v = VaultStore(tmp_path)
    a = v.add_subcategory(SubcategoryIn(category="business", name="Import LC", topics=["LC number"], how="h", when="w"))
    b = v.add_subcategory(SubcategoryIn(category="business", name="Import LC"))
    assert a["id"] == "my_import_lc" and b["id"] == "my_import_lc_2"
    new = v.add_subcategory(SubcategoryIn(category_name="Staff files", name="Leave application"))
    cats = {c["id"]: c for c in v.categories()}
    assert new["category"] == "my_staff_files" and cats["my_staff_files"]["builtin"] is False
    assert list(cats)[-1] == "other"
    e = v.create(EntryIn(category="business", subcategory="my_import_lc"))
    with pytest.raises(VaultError, match="move them first"):
        v.delete_subcategory("business", "my_import_lc")
    with pytest.raises(VaultError):
        v.delete_subcategory("identity", "nid")  # built-in
    v.delete(e["id"])
    v.delete_subcategory("business", "my_import_lc")
    assert "my_import_lc" not in {s["id"] for s in v.categories()[3]["subcategories"]}


def test_suggest_uses_only_words_read_on_the_document():
    cats = VaultStore("/nonexistent").categories()
    s = suggest(nid_doc(), cats)
    assert s["best"]["subcategory"] == "nid" and s["best"]["strength"] == "strong"
    assert "id no" in s["best"]["matched_words"] and "father" in s["best"]["matched_fields"]
    assert s["draft"]["title"] == "National ID card - KARIM HASAN"
    assert s["draft"]["how_to_use"].startswith("Match name")
    sanction = _doc("c" * 32, "scan.png", ["SANCTION LETTER", "Sanctioned Amount: 5,00,000/-", "Interest Rate: 9%"])
    assert suggest(sanction, cats)["best"]["subcategory"] == "sanction_letter"
    # "tin" inside "continuity" is not a TIN certificate
    cont = _doc("d" * 32, "x.png", ["Letter of Continuity"])
    assert suggest(cont, cats)["best"]["subcategory"] == "charge_documents"
    nothing = suggest(_doc("e" * 32, "x.png", ["hello world"]), cats)
    assert nothing["best"] is None and nothing["draft"]["category"] == "other"


def test_find_filters_search_and_due_dates(tmp_path):
    v = VaultStore(tmp_path)
    today = date(2026, 12, 4)
    lic = v.create(EntryIn(title="Trade licence - Karim Store", category="business", subcategory="trade_licence",
                           valid_until=today + timedelta(days=10), tags=["SME"]))
    old = v.create(EntryIn(title="Valuation", category="property", subcategory="valuation",
                           valid_until=today - timedelta(days=1)))
    nid = v.create(EntryIn(title="NID", category="identity", subcategory="nid", document_id="a" * 32))
    es = v.entries()
    assert due_state(lic, today) == "due_soon" and due_state(old, today) == "expired" and due_state(nid, today) is None
    assert [e["id"] for e in find(es, today, due="soon")] == [old["id"], lic["id"]]
    assert [e["id"] for e in find(es, today, category="identity")] == [nid["id"]]
    assert [e["id"] for e in find(es, today, tag="sme")] == [lic["id"]]
    hit = find(es, today, q="করিম", doc_text=lambda d: "নাম: করিম হাসান" if d == "a" * 32 else None)
    assert [(e["id"], e["match_in"]) for e in hit] == [(nid["id"], "document")]
    assert [e["id"] for e in find(es, today, q="karim store")] == [lic["id"]]
    wb = openpyxl.load_workbook(io.BytesIO(index_workbook(es, v.categories(), {"a" * 32: "nid.jpg"}, today)))
    assert wb.sheetnames == ["Vault", "Guidance"]
    rows = list(wb["Vault"].iter_rows(min_row=2, values_only=True))
    assert rows[0][:2] == ("Identity and KYC", "National ID card") and rows[0][8] == "nid.jpg"
    assert {r[7] for r in rows} == {"Expired", "Due soon", None}


@pytest.fixture
def client(settings):
    app = create_app(settings, registry=ProviderRegistry())
    with TestClient(app) as c:
        for d in (nid_doc(), application_doc()):
            app.state.storage.save_result(d)
        yield c


def test_api_vault_flow(client):
    cats = client.get("/vault/categories").json()
    assert cats["unfiled_documents"] == 2 and cats["entries"] == 0
    assert "keywords" not in cats["categories"][0]["subcategories"][0]
    un = client.get("/vault/unfiled").json()["documents"]
    nid = next(d for d in un if d["document_id"] == "a" * 32)
    made = client.post("/vault/entries", json=nid["draft"])
    assert made.status_code == 201 and made.json()["document_filename"] == "nid.jpg"
    eid = made.json()["id"]
    assert client.get("/vault/categories").json()["unfiled_documents"] == 1
    body = {**nid["draft"], "valid_until": (date.today() + timedelta(days=5)).isoformat(), "tags": ["Karim"]}
    assert client.put(f"/vault/entries/{eid}", json=body).json()["version"] == 2
    assert len(client.get(f"/vault/entries/{eid}/history").json()["versions"]) == 2
    assert [e["id"] for e in client.get("/vault/entries", params={"due": "soon"}).json()["entries"]] == [eid]
    found = client.get("/vault/entries", params={"q": "আব্দুল মালেক"}).json()["entries"]
    assert found and found[0]["match_in"] == "document"
    assert client.get("/vault/categories").json()["due_soon"] == 1
    x = client.get("/vault/index.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    sub = client.post("/vault/categories", json={"category": "loan", "name": "Insurance policy"})
    assert sub.status_code == 201
    assert client.delete(f"/vault/categories/loan/{sub.json()['id']}").json() == {"ok": True}
    assert client.post("/vault/entries", json={"category": "x", "subcategory": "y"}).status_code == 400
    assert client.post("/vault/entries", json={**nid["draft"], "document_id": "f" * 32}).status_code == 404
    assert client.post("/vault/entries", json={**nid["draft"], "document_id": "../x"}).status_code == 422
    assert client.get("/vault/suggest/" + "a" * 32).json()["best"]["subcategory"] == "nid"
    assert client.delete(f"/vault/entries/{eid}").json() == {"ok": True}
    assert client.get(f"/vault/entries/{eid}").status_code == 404
    assert client.get("/documents/" + "a" * 32 + "/result").status_code == 200  # the document stays


def test_an_application_with_an_nid_number_is_filed_as_an_application():
    cats = VaultStore("/nonexistent").categories()
    s = suggest(application_doc(), cats)
    assert s["best"]["subcategory"] == "application"
    assert all(o["subcategory"] != "nid" or o["score"] < s["best"]["score"] for o in s["others"])


def test_files_kept_with_an_entry_are_never_replaced_and_survive_removal(client, settings):
    e = client.post("/vault/entries", json={"title": "Karim loan file", "category": "loan",
                                            "subcategory": "application"}).json()
    url = f"/vault/entries/{e['id']}/files"
    a = client.post(url, files={"file": ("sanction_filled.docx", b"one", "application/octet-stream")}).json()
    b = client.post(url, files={"file": ("sanction_filled.docx", b"two", "application/octet-stream")}).json()
    assert a["name"] == "sanction_filled.docx" and b["name"] == "sanction_filled (2).docx"
    assert client.get(f"{url}/sanction_filled.docx").content == b"one"  # the first file is untouched
    assert {f["name"] for f in client.get(f"/vault/entries/{e['id']}").json()["files"]} == \
        {"sanction_filled.docx", "sanction_filled (2).docx"}
    assert client.post(url, files={"file": ("run.exe", b"x", "application/octet-stream")}).status_code == 400
    assert client.post(url, files={"file": ("../../evil.txt", b"x", "text/plain")}).json()["name"] == "evil.txt"
    assert client.get(f"{url}/..%2F..%2Fsecret").status_code == 404
    assert client.delete(f"/vault/entries/{e['id']}").status_code == 200
    removed = list((settings.data_dir / "_vault" / "_removed").iterdir())
    assert len(removed) == 1 and (removed[0] / "files" / "sanction_filled.docx").read_bytes() == b"one"
