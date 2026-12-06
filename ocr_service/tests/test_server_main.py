"""Packaged-service entry point: settings file, data folder, bundled models, parent watch."""
import os
import subprocess
import sys

from ocr_service import server_main


def test_configure_creates_settings_and_uses_bundled_models(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    for k in ("ANALYZER_DATA_DIR", "EASYOCR_MODEL_DIR", "EASYOCR_ALLOW_DOWNLOAD", "GEMINI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    app_dir = tmp_path / "app"
    (app_dir / "models").mkdir(parents=True)
    monkeypatch.setattr(server_main, "app_root", lambda: app_dir)
    root = server_main.configure(8765)
    assert root == tmp_path / "la" / "DocAnalyzer"
    settings = (root / "settings.env").read_text(encoding="utf-8")
    assert "GEMINI_API_KEY=" in settings
    assert os.environ["ANALYZER_DATA_DIR"] == str(root / "data")
    assert os.environ["EASYOCR_MODEL_DIR"] == str(app_dir / "models")
    assert os.environ["EASYOCR_ALLOW_DOWNLOAD"] == "0"
    assert os.environ.get("GEMINI_API_KEY", "") == ""  # empty template value sets nothing useful
    assert (root / "logs" / "service.log").exists()


def test_settings_file_does_not_override_environment(tmp_path, monkeypatch):
    f = tmp_path / "settings.env"
    f.write_text("# comment\nFOO_TEST_KEY=from_file\nBAR_TEST_KEY = two \nnot a setting\n", encoding="utf-8")
    monkeypatch.setenv("FOO_TEST_KEY", "from_env")
    monkeypatch.delenv("BAR_TEST_KEY", raising=False)
    server_main.load_settings_file(f)
    assert os.environ["FOO_TEST_KEY"] == "from_env"
    assert os.environ["BAR_TEST_KEY"] == "two"


def test_process_alive():
    assert server_main._process_alive(os.getpid())
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    assert not server_main._process_alive(p.pid)
