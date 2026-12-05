"""File names from what a document says: type + key topic; circulars add ref, date and the regulator's circular."""
from fastapi.testclient import TestClient

from ocr_service.naming import read_date, safe_name, suggest_name
from ocr_service.tests.test_loan import _doc, application_doc, nid_doc
from ocr_service.vault.taxonomy import BUILTIN_CATEGORIES as C

BANK = ["সোনালী ব্যাংক পিএলসি", "প্রধান কার্যালয়, ঢাকা", "ঋণ ও অগ্রিম বিভাগ",
        "স্মারক নং: প্রকা/ঋণ/২০২৬/১৪৫ তারিখ: ০৫/১২/২০২৬", "পরিপত্র নং ২৩/২০২৬",
        "বিষয়: কৃষি ও পল্লী ঋণ নীতিমালা ২০২৬-২৭ বাস্তবায়ন প্রসঙ্গে।",
        "উপর্যুক্ত বিষয়ে বাংলাদেশ ব্যাংক এর এসিএসপিডি সার্কুলার নং ০৪ তারিখ: ০২/১২/২০২৬ এর প্রতি দৃষ্টি আকর্ষণ করা হলো।"]
BB = ["BANGLADESH BANK", "Head Office", "Dhaka", "Banking Regulation and Policy Department", "BRPD Circular No. 12",
      "Date: March 10, 2026", "Managing Director/CEO", "All Scheduled Banks in Bangladesh", "Dear Sir,",
      "Subject: Loan classification and provisioning"]


def test_dates():
    assert read_date("তারিখ: ০৫/১২/২০২৬".replace("তারিখ: ", "")) == "05-12-2026"
    assert read_date("March 10, 2026") == "10-03-2026" and read_date("10th March 2026") == "10-03-2026"
    assert read_date("০২ ডিসেম্বর ২০২৬") == "02-12-2026"
    assert read_date("২১ অগ্রহায়ণ ১৪৩৩") is None  # Bangla calendar dates are not turned into Gregorian ones
    assert safe_name("a/b: c?", ".pdf") == "a-b - c.pdf"


def test_bank_circular_forwarding_a_bangladesh_bank_circular():
    r = suggest_name(_doc("c" * 32, "scan001.pdf", BANK), C)
    assert r["kind"] == "circular" and r["strength"] == "strong"
    assert r["name"] == ("কৃষি ও পল্লী ঋণ নীতিমালা ২০২৬-২৭ বাস্তবায়ন প্রসঙ্গে - Ref প্রকা-ঋণ-২০২৬-১৪৫ - 05-12-2026 "
                         "(BB ACSPD Circular No. 04 - 02-12-2026).pdf")
    assert r["parts"]["regulator"]["regulator"] == "Bangladesh Bank"


def test_regulators_own_circular_and_other_documents():
    r = suggest_name(_doc("d" * 32, "IMG_2034.jpg", BB), C)
    assert r["name"] == "Loan classification and provisioning - BB BRPD Circular No. 12 - 10-03-2026.jpg"
    assert r["parts"]["regulator"] is None
    assert suggest_name(nid_doc(), C)["name"] == "National ID card - KARIM HASAN.jpg"  # no birth date in the name
    assert suggest_name(application_doc(), C)["name"] == "Loan application - Karim Hasan - 04-12-2026.pdf"


def test_rename_keeps_the_original_and_its_extension(settings):
    from ocr_service.api.app import create_app
    from ocr_service.providers.registry import ProviderRegistry

    from .conftest import png_bytes, wait_job

    import numpy as np

    data = png_bytes(np.full((40, 40, 3), 255, np.uint8))
    with TestClient(create_app(settings, registry=ProviderRegistry())) as c:
        up = c.post("/documents", files={"file": ("scan.png", data)}).json()
        wait_job(c, up["job_id"])
        doc = up["document_id"]
        assert c.get(f"/documents/{doc}/suggest-name").json()["name"].endswith(".png")
        r = c.post(f"/documents/{doc}/name", json={"name": "Loan: classification?"}).json()
        assert r["filename"] == "Loan - classification.png" and r["renamed_from"] == "scan.png"
        r = c.post(f"/documents/{doc}/name", json={"name": "Second name.png"}).json()
        assert r["filename"] == "Second name.png" and r["renamed_from"] == "scan.png"
        orig = c.get(f"/documents/{doc}/original")
        assert orig.status_code == 200 and orig.content == data
        assert "Second%20name.png" in orig.headers["content-disposition"]
