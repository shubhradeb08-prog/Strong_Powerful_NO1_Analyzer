"""One chosen date format for fields, loan forms and file names; dates read in any style."""
from fastapi.testclient import TestClient

from ocr_service import dates
from ocr_service.api.app import create_app
from ocr_service.forms.fields import parse_date
from ocr_service.providers.registry import ProviderRegistry
from ocr_service.tests.test_loan import nid_doc


def test_dates_in_any_style_come_out_in_the_chosen_format():
    for text in ["05 Mar 1990", "05/03/1990", "05.03.1990", "০৫-০৩-১৯৯০", "৫ মার্চ ১৯৯০", "1990-03-05"]:
        assert parse_date(text)[0] == "1990-03-05", text
    assert dates.fmt("1990-03-05", "dd.mm.yyyy") == "05.03.1990"
    assert dates.fmt("1990-03-05", "mm.dd.yyyy") == "03.05.1990"
    assert dates.fmt("1990-03-05", "dd/mm/yyyy") == "05/03/1990"
    assert dates.fmt("1990-03-05", "mm/dd/yyyy") == "03/05/1990"
    assert dates.fmt("not a date") == "not a date"


def test_setting_applies_to_fields_loan_values_and_is_remembered(settings):
    app = create_app(settings, registry=ProviderRegistry())
    with TestClient(app) as c:
        d = nid_doc()
        app.state.storage.save_result(d)
        assert c.get("/settings/date-format").json()["format"] == "dd/mm/yyyy"
        assert c.put("/settings/date-format", json={"format": "yyyy"}).status_code == 400
        r = c.put("/settings/date-format", json={"format": "DD.MM.YYYY"}).json()
        assert r["format"] == "dd.mm.yyyy" and r["example"] == "31.12.2026"
        f = next(x for x in c.get(f"/documents/{d.document_id}/result").json()["fields"] if x["key"] == "date_of_birth")
        assert f["value"] == "05 Mar 1990" and f["display_value"] == "05.03.1990"  # as printed, and as written out
        from ocr_service.loan.check import merged_values
        from ocr_service.loan.check import TemplateStore
        values, _ = merged_values([d], TemplateStore(settings.data_dir / "_t").get("loan_file"))
        assert values["date_of_birth"] == "05.03.1990"
    dates.load(settings.data_dir / "_prefs.json")
    assert dates.current() == "dd.mm.yyyy"
    dates.set_format("dd/mm/yyyy")
