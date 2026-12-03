"""Start the packaged service, check it answers and that local OCR is ready, then stop it.

    python packaging/smoke_test_service.py dist/doc_analyzer_service/doc_analyzer_service[.exe]
"""
import json
import subprocess
import sys
import time
import urllib.request

PORT = 8791
exe = sys.argv[1]
proc = subprocess.Popen([exe, "--port", str(PORT)])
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
    print("smoke test passed")
finally:
    proc.kill()
