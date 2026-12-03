"""In-app Gemini key setting and the diagnostics report."""
import os

import pytest
from fastapi.testclient import TestClient

from ocr_service.api.app import create_app
from ocr_service.providers.registry import ProviderRegistry
from ocr_service.settings_file import set_value

KEY = "AIzaTEST_not_a_real_key_0123456789"


@pytest.fixture
def client(settings, tmp_path, monkeypatch):
    f = tmp_path / "settings.env"
    f.write_text("# comment kept\nGEMINI_API_KEY=\nOTHER=1\n", encoding="utf-8")
    monkeypatch.setenv("ANALYZER_SETTINGS_FILE", str(f))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with TestClient(create_app(settings, registry=ProviderRegistry())) as c:
        c.settings_file = f
        yield c


def test_set_and_remove_gemini_key(client):
    assert client.get("/settings/cloud").json()["gemini_key_set"] is False
    r = client.put("/settings/gemini-key", json={"api_key": f"  {KEY}  "})
    assert r.status_code == 200 and r.json()["ok"]
    assert KEY not in r.text  # never echoed back
    text = client.settings_file.read_text(encoding="utf-8")
    assert f"GEMINI_API_KEY={KEY}" in text and "# comment kept" in text and "OTHER=1" in text
    assert text.count("GEMINI_API_KEY") == 1
    assert os.environ["GEMINI_API_KEY"] == KEY
    cloud = client.get("/settings/cloud").json()
    assert cloud["gemini_key_set"] is True and KEY not in str(cloud)
    assert client.delete("/settings/gemini-key").json()["ok"]
    assert "GEMINI_API_KEY=\n" in client.settings_file.read_text(encoding="utf-8")
    assert "GEMINI_API_KEY" not in os.environ


@pytest.mark.parametrize("bad", ["short", "has space " + "x" * 30, "x" * 300, "ключ" * 10])
def test_rejects_bad_keys(client, bad):
    r = client.put("/settings/gemini-key", json={"api_key": bad})
    assert r.status_code == 400
    assert "GEMINI_API_KEY=\n" in client.settings_file.read_text(encoding="utf-8")


def test_not_editable_without_settings_file(settings, monkeypatch):
    monkeypatch.delenv("ANALYZER_SETTINGS_FILE", raising=False)
    with TestClient(create_app(settings, registry=ProviderRegistry())) as c:
        assert c.get("/settings/cloud").json()["settings_editable"] is False
        assert c.put("/settings/gemini-key", json={"api_key": KEY}).status_code == 409


def test_browser_pages_cannot_set_key_without_preflight(client):
    r = client.options("/settings/gemini-key", headers={"Origin": "https://evil.example",
                                                         "Access-Control-Request-Method": "PUT"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


def test_set_value_adds_missing_key_and_rejects_newlines(tmp_path):
    f = tmp_path / "s.env"
    set_value(f, "GEMINI_API_KEY", "abc")
    assert f.read_text(encoding="utf-8") == "GEMINI_API_KEY=abc\n"
    with pytest.raises(Exception):
        set_value(f, "GEMINI_API_KEY", "a\nEVIL=1")


def test_diagnostics(client):
    d = client.get("/diagnostics").json()
    assert {"service_version", "providers", "log_tail", "data_dir"} <= set(d)
