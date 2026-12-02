"""Synthetic fixtures only. No real or sensitive documents are used."""
from __future__ import annotations

import io
import time

import cv2
import pymupdf as fitz
import numpy as np
import pytest
from PIL import Image

from ocr_service.config import Settings


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(data_dir=tmp_path / "data", max_file_bytes=20 * 1024 * 1024, max_pages=20,
                    max_pixels=40_000_000, render_dpi=150)


def text_page(w: int = 1240, h: int = 1754, lines: int = 18, two_columns: bool = False) -> np.ndarray:
    img = np.full((h, w, 3), 255, np.uint8)
    y = 120
    cv2.putText(img, "SYNTHETIC TEST DOCUMENT", (100, y), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 0), 3)
    y += 100
    for i in range(lines):
        if two_columns:
            cv2.putText(img, f"Left column line {i}", (80, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
            cv2.putText(img, f"Right column line {i}", (700, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
        else:
            cv2.putText(img, f"Line {i}: the quick brown fox jumps over the lazy dog", (100, y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
        y += 70
    return img


def png_bytes(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def jpeg_with_exif_orientation(img: np.ndarray, orientation: int) -> bytes:
    pil = Image.fromarray(img[:, :, ::-1])
    exif = Image.Exif()
    exif[0x0112] = orientation
    b = io.BytesIO()
    pil.save(b, format="JPEG", exif=exif, quality=95)
    return b.getvalue()


def text_pdf(pages: int = 2, password: str | None = None) -> bytes:
    doc = fitz.open()
    for p in range(pages):
        page = doc.new_page()
        page.insert_text((72, 80), f"Heading for page {p + 1}", fontsize=22)
        page.insert_text((72, 130), "This is synthetic body text used only for automated tests.", fontsize=11)
        page.insert_text((72, 150), "A second line of body text on the same page.", fontsize=11)
    kw = {}
    if password:
        kw = dict(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password + "o")
    out = doc.tobytes(**kw)
    doc.close()
    return out


def scanned_pdf(img: np.ndarray, pages: int = 1, blank_last: bool = False) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=595, height=842)
        if blank_last and i == pages - 1:
            continue
        page.insert_image(page.rect, stream=png_bytes(img))
    out = doc.tobytes()
    doc.close()
    return out


def docx_bytes() -> bytes:
    import docx

    d = docx.Document()
    d.sections[0].header.paragraphs[0].text = "Synthetic header"
    d.add_heading("Synthetic Title", level=1)
    d.add_paragraph("First paragraph of synthetic content.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text = "Name"
    t.cell(0, 1).text = "Value"
    t.cell(1, 0).text = "Amount"
    t.cell(1, 1).text = "1234"
    d.add_paragraph("Paragraph after the table.")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def wait_job(client, job_id: str, timeout: float = 60.0) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        j = client.get(f"/jobs/{job_id}").json()
        if j["status"] in ("completed", "partial", "failed", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError("job did not finish")
