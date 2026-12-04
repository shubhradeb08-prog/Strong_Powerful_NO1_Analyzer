"""Download the EasyOCR Bengali + English models into a folder (used by the installer build).

    python packaging/download_models.py <folder>
"""
import sys
from pathlib import Path

import easyocr

out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
easyocr.Reader(["bn", "en"], gpu=False, model_storage_directory=str(out), download_enabled=True, verbose=False)
# English-only model: weak lines in English and digits are read again with it (much better than the Bengali model)
easyocr.Reader(["en"], gpu=False, model_storage_directory=str(out), download_enabled=True, verbose=False)
if not (out / "english_g2.pth").exists():
    sys.exit("the English model was not downloaded")
files = sorted(p.name for p in out.glob("*.pth"))
if not files:
    sys.exit("no models were downloaded")
print("models:", ", ".join(files))
