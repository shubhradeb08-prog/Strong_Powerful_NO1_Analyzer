"""Tesseract as a second reader of single Bengali lines (never the page reader).

EasyOCR reads the page. When a weak line is read again from several edited copies,
Tesseract's Bengali model can add its own readings of the same copies to the vote.
Used only when the tesseract program and its Bengali model are on this computer.
"""
from __future__ import annotations

import os
import shutil
import sys
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np


def _bundled() -> Path:
    """The Tesseract folder shipped next to the packaged service (installer build)."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
    return base / "tesseract"


@lru_cache(maxsize=1)
def tessdata_dir() -> Optional[str]:
    """A folder with ben.traineddata, preferring the bundled 'best' model."""
    for d in (os.environ.get("ANALYZER_TESSDATA", ""), str(_bundled() / "tessdata"),
              str(Path(__file__).resolve().parents[2] / "tessdata")):
        if d and (Path(d) / "ben.traineddata").exists():
            return d
    for d in ("/usr/share/tesseract-ocr/5/tessdata", "/usr/share/tesseract-ocr/4.00/tessdata",
              r"C:\Program Files\Tesseract-OCR\tessdata"):
        if (Path(d) / "ben.traineddata").exists():
            return d
    return None


@lru_cache(maxsize=1)
def available() -> bool:
    if os.environ.get("ANALYZER_TESSERACT_VOTE", "1") == "0":
        return False
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    exe = os.environ.get("TESSERACT_CMD")
    if exe is None and (_bundled() / "tesseract.exe").exists():
        exe = str(_bundled() / "tesseract.exe")
    exe = exe or shutil.which("tesseract")
    if exe is None and Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe").exists():
        exe = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if exe is None or tessdata_dir() is None:
        return False
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = exe
    return True


def read_line(gray: np.ndarray, latin: bool = False) -> tuple[str, float]:
    """(text, confidence 0..1) for one line crop."""
    import pytesseract

    h = gray.shape[0]
    img = gray
    if h < 48:  # Tesseract wants letters about 30 px high
        import cv2
        f = 48.0 / max(1, h)
        img = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
    cfg = f'--tessdata-dir "{tessdata_dir()}" --psm 7'
    d = pytesseract.image_to_data(img, lang="eng" if latin else "ben", config=cfg,
                                  output_type=pytesseract.Output.DICT)
    words, confs = [], []
    for t, c in zip(d["text"], d["conf"]):
        if t.strip() and float(c) >= 0:
            words.append(t.strip())
            confs.append(float(c) / 100.0)
    if not words:
        return "", 0.0
    return " ".join(words), sum(confs) / len(confs)
