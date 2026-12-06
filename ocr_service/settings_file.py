"""Read and update the service's settings file (KEY=VALUE lines), e.g. the Gemini key.

The packaged service keeps it at %LOCALAPPDATA%\\DocAnalyzer\\settings.env and names it in
ANALYZER_SETTINGS_FILE. Values are never logged or returned by the API.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


class SettingsFileError(Exception):
    pass


def settings_path() -> Optional[Path]:
    raw = os.environ.get("ANALYZER_SETTINGS_FILE", "").strip()
    return Path(raw) if raw else None


def set_value(path: Path, key: str, value: Optional[str]) -> None:
    """Set (or with value None, clear) KEY in the file, keeping every other line as it is."""
    if not _KEY_RE.match(key):
        raise SettingsFileError("invalid setting name")
    if value is not None and ("\n" in value or "\r" in value):
        raise SettingsFileError("value must be one line")
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    new_line = f"{key}={value or ''}"
    out, found = [], False
    for line in lines:
        s = line.strip()
        if not s.startswith("#") and "=" in s and s.split("=", 1)[0].strip() == key:
            if not found:
                out.append(new_line)
                found = True
            continue
        out.append(line)
    if not found:
        out.append(new_line)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.replace(tmp, path)
