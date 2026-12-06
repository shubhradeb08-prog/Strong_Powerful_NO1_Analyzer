import io
import zipfile

import pytest

from ocr_service.storage import Storage, StorageError, safe_display_name
from ocr_service.validation import DOCX_MIME, ValidationError, validate_upload

from .conftest import docx_bytes, png_bytes, text_page, text_pdf


def test_detects_types_from_bytes_not_names(settings):
    assert validate_upload(text_pdf(1), settings).media_type == "application/pdf"
    assert validate_upload(png_bytes(text_page()), settings).media_type == "image/png"
    assert validate_upload(docx_bytes(), settings).media_type == DOCX_MIME


@pytest.mark.parametrize("data,code", [
    (b"", "empty_file"),
    (b"hello world, not a document", "unsupported_format"),
    (b"PK\x03\x04garbage-not-a-zip", "corrupt_file"),
])
def test_rejects_bad_input(settings, data, code):
    with pytest.raises(ValidationError) as e:
        validate_upload(data, settings)
    assert e.value.code == code


def test_rejects_oversize(settings):
    big = b"%PDF-" + b"0" * (settings.max_file_bytes + 1)
    with pytest.raises(ValidationError) as e:
        validate_upload(big, settings)
    assert e.value.code == "file_too_large"


def test_docx_decompression_limit(settings):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<w/>")
        z.writestr("word/big.bin", b"\0" * (settings.max_docx_uncompressed_bytes + 10))
    with pytest.raises(ValidationError) as e:
        validate_upload(b.getvalue(), settings)
    assert e.value.code == "decompression_limit"


@pytest.mark.parametrize("name,expected", [
    ("../../etc/passwd", "passwd"),
    ("C:\\Users\\x\\scan.pdf", "scan.pdf"),
    ("..", "document"),
    ("bad<>|name.png", "bad_name.png"),
    ("ঋণ আবেদন ফরম.pdf", "ঋণ আবেদন ফরম.pdf"),
    ("tab\tand\nnewline.pdf", "tab_and_newline.pdf"),
])
def test_safe_display_name(name, expected):
    assert safe_display_name(name) == expected


def test_storage_blocks_traversal_and_overwrite(tmp_path):
    s = Storage(tmp_path)
    doc = "a" * 32
    with pytest.raises(StorageError):
        s.path("../" + doc, "original", "x.pdf")
    with pytest.raises(StorageError):
        s.path(doc, "original", "../x.pdf")
    with pytest.raises(StorageError):
        s.path(doc, "secrets", "x")
    s.write_new(doc, "original", "original.pdf", b"1")
    with pytest.raises(FileExistsError):
        s.write_new(doc, "original", "original.pdf", b"2")
    assert s.path(doc, "original", "original.pdf").read_bytes() == b"1"


def test_storage_cleanup_and_delete(tmp_path):
    s = Storage(tmp_path)
    doc = "b" * 32
    s.write_new(doc, "original", "o.png", b"1")
    s.write_new(doc, "variants", "v.png", b"2")
    s.write_new(doc, "rendered", "r.png", b"3")
    s.cleanup_temporary(doc)
    assert s.path(doc, "original", "o.png").exists()
    assert not (tmp_path / doc / "variants" / "v.png").exists()
    assert s.delete(doc)
    assert not (tmp_path / doc).exists()
