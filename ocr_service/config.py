"""Settings from environment variables only. No secrets in code."""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    max_file_bytes: int
    max_pages: int
    max_pixels: int
    render_dpi: int
    max_docx_uncompressed_bytes: int = 200 * 1024 * 1024
    allowed_media_types: tuple[str, ...] = field(
        default=(
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "image/jpeg",
            "image/png",
            "image/tiff",
            "image/bmp",
            "image/heic",
            "image/heif",
        )
    )


def load_settings() -> Settings:
    data_dir = os.environ.get("ANALYZER_DATA_DIR", "").strip()
    path = Path(data_dir) if data_dir else Path(tempfile.gettempdir()) / "analyzer_data"
    return Settings(
        data_dir=path,
        max_file_bytes=_int("ANALYZER_MAX_FILE_MB", 50) * 1024 * 1024,
        max_pages=_int("ANALYZER_MAX_PAGES", 200),
        max_pixels=_int("ANALYZER_MAX_PIXELS", 80_000_000),
        render_dpi=_int("ANALYZER_RENDER_DPI", 200),
    )
