"""Start the packaged service, check it answers and that local OCR is ready, then stop it.

    python packaging/smoke_test_service.py dist/doc_analyzer_service/doc_analyzer_service[.exe]
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

PORT = 8791
exe = sys.argv[1]
# The packaged service has no console; it writes everything to this log (see ocr_service/server_main.py).
_base = os.environ.get("LOCALAPPDATA")
LOG = (os.path.join(_base, "DocAnalyzer") if _base else os.path.join(os.path.expanduser("~"), ".docanalyzer"))
LOG = os.path.join(LOG, "logs", "service.log")
_log_start = os.path.getsize(LOG) if os.path.exists(LOG) else 0


def show_service_log() -> None:
    """Print what the service logged during this test, so a crash shows its reason in CI."""
    if not os.path.exists(LOG):
        print("(no service log found at", LOG, ")")
        return
    with open(LOG, encoding="utf-8", errors="replace") as f:
        f.seek(_log_start)
        lines = f.read().splitlines()
    print(f"---- last {min(len(lines), 80)} lines of the service log ----")
    print("\n".join(lines[-80:]))
    print("---- end of service log ----")


def get_json(path: str, timeout: float = 10):
    """GET a JSON answer; if the service has stopped, say so with its exit code instead of a bare traceback."""
    for attempt in range(3):
        if proc.poll() is not None:
            sys.exit(f"the service stopped (exit code {proc.returncode}) while the test was asking for {path}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=timeout) as r:
                return json.load(r)
        except OSError:  # URLError wraps "connection refused"
            if attempt == 2:
                raise
            time.sleep(2)


proc = subprocess.Popen([exe, "--port", str(PORT)])
ok = False
try:
    deadline = time.time() + 180
    while True:
        if proc.poll() is not None:
            sys.exit(f"service exited with code {proc.returncode}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/providers", timeout=5) as r:
                providers = json.load(r)["providers"]
            break
        except OSError:
            if time.time() > deadline:
                sys.exit("service did not answer within 180 s")
            time.sleep(2)
    local = next(p for p in providers if p["provider_id"] == "easyocr_local")
    print("easyocr_local:", local["configured"], local["message"])
    if not local["configured"]:
        sys.exit("local OCR is not ready in the packaged service")
    health = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=10))
    print("Bengali second reader (Tesseract):", health.get("bengali_second_reader"))
    print("Service version:", health.get("version"))
    if os.environ.get("APP_VERSION") and health.get("version") != os.environ["APP_VERSION"]:
        sys.exit(f"service reports version {health.get('version')}, expected {os.environ['APP_VERSION']}")
    if "--expect-tesseract" in sys.argv and not health.get("bengali_second_reader"):
        sys.exit("the bundled Tesseract Bengali reader is not found by the packaged service")
    # Read a small page whose file name is Bengali: catches text-encoding problems on Windows.
    import io
    import uuid

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (700, 160), "white")
    ImageDraw.Draw(img).text((20, 60), "Loan amount 25000", fill="black", font_size=40)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"\u098b\u09a3 test.png\"\r\n"
            f"Content-Type: image/png\r\n\r\n").encode("utf-8") \
        + buf.getvalue() + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/documents", body,
                                 {"Content-Type": f"multipart/form-data; boundary={b}"})
    doc = json.load(urllib.request.urlopen(req, timeout=30))
    for _ in range(150):
        job = get_json(f"/jobs/{doc['job_id']}")
        if job["status"] in ("completed", "failed", "cancelled"):
            break
        time.sleep(2)
    print("job:", job["status"])
    if job["status"] != "completed":
        sys.exit("the test page was not processed")
    res = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/documents/{doc['document_id']}/result", timeout=30))
    review = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/documents/{doc['document_id']}/review", timeout=30)
    text = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/documents/{doc['document_id']}/export/txt", timeout=30).read()
    print("file name:", res["filename"].encode("unicode_escape").decode(), "review:", review.status,
          "text:", text.decode("utf-8").strip().splitlines()[-1:])
    # Loan tools need openpyxl and python-docx inside the packaged service.
    xreq = urllib.request.Request(f"http://127.0.0.1:{PORT}/loan/batch.xlsx", json.dumps(
        {"document_ids": [doc["document_id"]], "template_id": "loan_application"}).encode(),
        {"Content-Type": "application/json"})
    xlsx = urllib.request.urlopen(xreq, timeout=60).read()
    sample = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/loan/sample-format/docx", timeout=30).read()
    words = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/loan/words?amount=125000", timeout=10))
    print("loan tools: excel", len(xlsx), "bytes, sample", len(sample), "bytes, words:", words["words_en"])
    if xlsx[:2] != b"PK" or sample[:2] != b"PK" or words["words_en"] != "One Lakh Twenty Five Thousand Taka Only":
        sys.exit("loan tools are not working in the packaged service")
    # Documents vault: suggestion, filing and the Excel index.
    sug = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/vault/suggest/{doc['document_id']}", timeout=30))
    vreq = urllib.request.Request(f"http://127.0.0.1:{PORT}/vault/entries", json.dumps(sug["draft"]).encode(),
                                  {"Content-Type": "application/json"})
    entry = json.load(urllib.request.urlopen(vreq, timeout=30))
    vx = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/vault/index.xlsx", timeout=60).read()
    cats = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/vault/categories", timeout=30))
    print("vault: filed under", entry["category"], "/", entry["subcategory"], "entries", cats["entries"],
          "excel", len(vx), "bytes")
    if cats["entries"] != 1 or vx[:2] != b"PK":
        sys.exit("the documents vault is not working in the packaged service")
    creq = urllib.request.Request(f"http://127.0.0.1:{PORT}/text/convert", json.dumps(
        {"text": "\u0995\u09b0\u09bf\u09ae", "to": "bijoy"}).encode(), {"Content-Type": "application/json"})
    conv = json.load(urllib.request.urlopen(creq, timeout=10))
    print("SutonnyMJ converter:", conv["text"])
    if conv["text"] != "Kwig":
        sys.exit("the SutonnyMJ converter is not working in the packaged service")
    print("smoke test passed")
    ok = True
finally:
    if not ok:
        show_service_log()
    proc.kill()
