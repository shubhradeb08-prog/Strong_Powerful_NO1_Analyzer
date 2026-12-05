"""Entry point for the packaged (frozen) analysis service.

Used by the Windows installer build (PyInstaller). It:
- stores data under %LOCALAPPDATA%\\DocAnalyzer (or ~/.docanalyzer elsewhere),
- reads optional settings from <data root>\\settings.env (e.g. GEMINI_API_KEY),
- uses the EasyOCR models bundled next to the executable (no download),
- logs to a file (the packaged service has no console window),
- listens on 127.0.0.1 only.

Run from source the same way:  python -m ocr_service.server_main --port 8765
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path


def app_root() -> Path:
    """Folder holding the executable (frozen) or the repository (source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_root() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) / "DocAnalyzer" if base else Path.home() / ".docanalyzer"
    root.mkdir(parents=True, exist_ok=True)
    return root


def load_settings_file(path: Path) -> None:
    """KEY=VALUE lines; existing environment variables win. Values are never logged."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


SETTINGS_TEMPLATE = """# Document Analyzer settings. Lines starting with # are ignored.
# Optional cloud second opinion (Google Gemini, free key, no card):
#   1. Create a key at https://aistudio.google.com/apikey
#   2. Put it after the = sign below, save, and restart Document Analyzer.
# On the free tier Google may use what you send to improve its products.
GEMINI_API_KEY=
"""


def configure(port: int) -> Path:
    root = data_root()
    settings_file = root / "settings.env"
    if not settings_file.exists():
        settings_file.write_text(SETTINGS_TEMPLATE, encoding="utf-8")
    load_settings_file(settings_file)
    os.environ.setdefault("ANALYZER_SETTINGS_FILE", str(settings_file))
    os.environ.setdefault("ANALYZER_DATA_DIR", str(root / "data"))
    bundled = app_root() / "models"
    if bundled.exists():
        os.environ.setdefault("EASYOCR_MODEL_DIR", str(bundled))
        os.environ.setdefault("EASYOCR_ALLOW_DOWNLOAD", "0")
    log_dir = root / "logs"
    log_dir.mkdir(exist_ok=True)
    # A windowed (no console) executable has no stdout/stderr; send them to the log.
    log_file = open(log_dir / "service.log", "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = log_file
    if sys.stderr is None:
        sys.stderr = log_file
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(log_file)],
        force=True,
    )
    logging.getLogger("analyzer").info("service starting on 127.0.0.1:%d, data=%s", port, os.environ["ANALYZER_DATA_DIR"])
    return root


def _process_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            # 87 = ERROR_INVALID_PARAMETER: no process with this id. Any other error
            # (e.g. access denied) means we cannot tell, so keep running.
            return kernel32.GetLastError() != 87
        try:
            return kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT: still running
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def watch_parent(pid: int, interval: float = 5.0) -> None:
    """Exit when the app that started the service is gone (e.g. it crashed), so no
    orphaned service keeps running in the background."""
    import threading
    import time

    def loop() -> None:
        while True:
            time.sleep(interval)
            if not _process_alive(pid):
                logging.getLogger("analyzer").info("app closed; service stopping")
                os._exit(0)

    threading.Thread(target=loop, name="parent-watch", daemon=True).start()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Document Analyzer service")
    ap.add_argument("--port", type=int, default=int(os.environ.get("ANALYZER_PORT", "8765")))
    ap.add_argument("--parent-pid", type=int, default=0, help="stop when this process exits")
    args = ap.parse_args(argv)
    configure(args.port)
    if args.parent_pid > 0:
        watch_parent(args.parent_pid)

    import uvicorn

    from ocr_service.api.app import create_app

    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
