"""One date format for everything the app writes out: fields, exports, bank forms, Excel and file names.

Dates are read in any style (05/03/1990, 5 Mar 1990, ০৫-০৩-১৯৯০, ৫ মার্চ ১৯৯০) and kept as ISO
(1990-03-05) inside; this module writes them in the format chosen in Settings. Numbers on documents are read
day first (the Bangladesh way) whatever format is chosen for output.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

FORMATS = {"dd.mm.yyyy": "%d.%m.%Y", "mm.dd.yyyy": "%m.%d.%Y", "dd/mm/yyyy": "%d/%m/%Y", "mm/dd/yyyy": "%m/%d/%Y"}
DEFAULT = "dd/mm/yyyy"
_current = os.environ.get("ANALYZER_DATE_FORMAT", DEFAULT).lower()
_prefs: Optional[Path] = None


def load(prefs_file: Path) -> None:
    """Reads the chosen format from the service's preferences file."""
    global _current, _prefs
    _prefs = prefs_file
    try:
        v = json.loads(prefs_file.read_text(encoding="utf-8")).get("date_format")
        if v in FORMATS:
            _current = v
    except (OSError, ValueError):
        pass


def current() -> str:
    return _current if _current in FORMATS else DEFAULT


def set_format(fmt: str) -> str:
    global _current
    fmt = fmt.lower().strip()
    if fmt not in FORMATS:
        raise ValueError(f"date format must be one of {', '.join(FORMATS)}")
    _current = fmt
    if _prefs is not None:
        data = {}
        try:
            data = json.loads(_prefs.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        data["date_format"] = fmt
        _prefs.parent.mkdir(parents=True, exist_ok=True)
        tmp = _prefs.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, _prefs)
    return fmt


def fmt(iso: Optional[str], style: Optional[str] = None) -> Optional[str]:
    """1990-03-05 -> 05/03/1990 (or the chosen style). Anything not an ISO date is returned unchanged."""
    if not iso:
        return iso
    from datetime import date

    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    return d.strftime(FORMATS.get((style or current()), FORMATS[DEFAULT]))


def for_file_name(iso: Optional[str]) -> Optional[str]:
    """Like fmt, but "/" (not allowed in Windows file names) becomes "-"."""
    v = fmt(iso)
    return v.replace("/", "-") if v else v
