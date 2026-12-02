"""Input validation: detect the real file type from its bytes, not its name."""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass

from .config import Settings


class ValidationError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@dataclass
class Detected:
    media_type: str
    kind: str  # pdf | docx | image


def sniff(data: bytes) -> Detected:
    head = data[:16]
    if data[:5] == b"%PDF-" or b"%PDF-" in data[:1024]:
        return Detected("application/pdf", "pdf")
    if head.startswith(b"\xff\xd8\xff"):
        return Detected("image/jpeg", "image")
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return Detected("image/png", "image")
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return Detected("image/tiff", "image")
    if head.startswith(b"BM"):
        return Detected("image/bmp", "image")
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"):
        return Detected("image/heic", "image")
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" in z.namelist():
                    return Detected(DOCX_MIME, "docx")
        except zipfile.BadZipFile:
            raise ValidationError("corrupt_file", "The file looks like a ZIP/DOCX but is damaged.")
    raise ValidationError("unsupported_format", "Unsupported or unrecognised file format.")


def check_docx_bomb(data: bytes, settings: Settings) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        total = sum(i.file_size for i in z.infolist())
        if total > settings.max_docx_uncompressed_bytes:
            raise ValidationError("decompression_limit", "The DOCX expands beyond the allowed size.")
        if len(z.infolist()) > 10_000:
            raise ValidationError("decompression_limit", "The DOCX contains too many parts.")
        bad = z.testzip()
        if bad is not None:
            raise ValidationError("corrupt_file", "The DOCX is damaged.")


def validate_upload(data: bytes, settings: Settings) -> Detected:
    if not data:
        raise ValidationError("empty_file", "The file is empty.")
    if len(data) > settings.max_file_bytes:
        raise ValidationError(
            "file_too_large",
            f"The file is larger than the {settings.max_file_bytes // (1024 * 1024)} MB limit.",
        )
    detected = sniff(data)
    if detected.media_type not in settings.allowed_media_types:
        raise ValidationError("unsupported_format", f"{detected.media_type} is not allowed.")
    if detected.kind == "docx":
        check_docx_bomb(data, settings)
    return detected
