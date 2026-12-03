"""Download the EasyOCR Bengali + English models into a folder (used by the installer build).

    python packaging/download_models.py <folder>
"""
import sys
from pathlib import Path

import easyocr

out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
easyocr.Reader(["bn", "en"], gpu=False, model_storage_directory=str(out), download_enabled=True, verbose=False)
files = sorted(p.name for p in out.glob("*.pth"))
if not files:
    sys.exit("no models were downloaded")
print("models:", ", ".join(files))
