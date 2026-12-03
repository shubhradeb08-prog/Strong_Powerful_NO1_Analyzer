"""Windows reads text files as cp1252 unless told otherwise, which broke Bengali results
("Error 500" when opening a document). Every text read/write must name UTF-8."""
import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_all_text_file_io_names_an_encoding():
    bad = []
    for f in ROOT.rglob("*.py"):
        if "tests" in f.parts:
            continue
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            kws = {k.arg for k in node.keywords}
            if name in ("read_text", "write_text") and "encoding" not in kws:
                if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "tw":
                    continue  # PyMuPDF TextWriter.write_text, not a file
                bad.append(f"{f.relative_to(ROOT)}:{node.lineno}")
            if name == "open" and isinstance(fn, ast.Name):
                mode = node.args[1].value if len(node.args) > 1 and isinstance(node.args[1], ast.Constant) else "r"
                if "b" not in str(mode) and "encoding" not in kws:
                    bad.append(f"{f.relative_to(ROOT)}:{node.lineno}")
    assert not bad, f"text file IO without encoding=: {bad}"


def test_bengali_result_roundtrip_without_default_encoding(tmp_path):
    """Save and load a result with Bengali text while any use of the platform default
    encoding is an error (what happens silently on Windows)."""
    code = f"""
import warnings
from ocr_service.storage import Storage
from ocr_service.domain.models import DocumentResult
s = Storage(r"{tmp_path}")
r = DocumentResult(document_id="a" * 32, filename="ঋণ আবেদন.pdf", media_type="application/pdf",
                   size_bytes=1, sha256="0" * 64, original_ref="x")
s.save_result(r)
assert s.load_result("a" * 32).filename == "ঋণ আবেদন.pdf"
print("ok")
"""
    out = subprocess.run([sys.executable, "-X", "warn_default_encoding", "-W", "error::EncodingWarning", "-c", code],
                         cwd=ROOT.parent, capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip() == "ok"
