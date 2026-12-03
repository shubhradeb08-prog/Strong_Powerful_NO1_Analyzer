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
        job = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/jobs/{doc['job_id']}", timeout=10))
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
    print("smoke test passed")
finally:
    proc.kill()
