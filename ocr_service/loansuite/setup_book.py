"""Read LoanSuite's own export of forms and fields ("LoanSuite_ফর্ম_ও_ঘর.xlsx", made from
LoanSuite's Excel screen) to learn which fields the user's forms really use.

Only the field list and which form uses which field are kept. The text around each placed
field (আশেপাশের লেখা) is not kept: it can hold wording from the bank's own forms.
"""
from __future__ import annotations

import difflib
import io
import json
import re
import unicodedata

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

from ..forms.fields import match_label, to_ascii_digits
from . import catalog

MAX_BOOK_BYTES = 10 << 20


class SetupError(ValueError):
    pass


def _norm(s: Optional[str]) -> str:
    s = unicodedata.normalize("NFC", str(s or "")).casefold()
    return "".join(ch for ch in s if unicodedata.category(ch)[0] in "LMN")


def clean_key(raw: Optional[str]) -> str:
    """'{{loan_amount|lakh}}' / 'father_name~ের' / ' mobile_no ' -> the bare key."""
    k = str(raw or "").strip().strip("{}").strip()
    k = k.split("|", 1)[0].split("~", 1)[0].strip()
    return k if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", k) else ""


def parse_numbers(text) -> list[int]:
    """'১, ২, ৫-৭' -> [1, 2, 5, 6, 7]; anything else in the text is ignored."""
    out: list[int] = []
    for a, b in re.findall(r"(\d+)\s*(?:[-–]\s*(\d+))?", to_ascii_digits(str(text or ""))):
        lo, hi = int(a), int(b or a)
        if hi < lo or hi - lo > 500:
            hi = lo
        out.extend(range(lo, hi + 1))
    return list(dict.fromkeys(out))


def _table(ws, want: Iterable[str]) -> tuple[dict[str, int], list[tuple]]:
    """Find the header row (first 10 rows) that names the wanted columns; return column index by name."""
    want = list(want)
    rows = list(ws.iter_rows(values_only=True))
    for i, row in enumerate(rows[:10]):
        names = {_norm(c): j for j, c in enumerate(row) if c is not None}
        cols = {}
        for w in want:
            nw = _norm(w)
            j = names.get(nw)
            if j is None:
                j = next((idx for n, idx in names.items() if n.startswith(nw)), None)
            if j is not None:
                cols[w] = j
        if want[0] in cols:
            return cols, rows[i + 1:]
    return {}, []


def _sheet(wb, name: str):
    for ws in wb.worksheets:
        if _norm(ws.title) == _norm(name):
            return ws
    return None


def _cell(row: tuple, cols: dict, name: str):
    j = cols.get(name)
    return row[j] if j is not None and j < len(row) else None


def read_book(data: bytes, filename: str = "") -> dict:
    """The user's LoanSuite fields and forms, each field matched to what the analyzer can read."""
    import openpyxl

    if len(data) > MAX_BOOK_BYTES:
        raise SetupError("the file is too large for a LoanSuite forms-and-fields export")
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise SetupError("this is not an Excel file that can be opened")
    ws_fields = _sheet(wb, "ঘর")
    if ws_fields is None:
        raise SetupError('no sheet named "ঘর": export it from LoanSuite\'s Excel screen (ফর্ম ও ঘর)')

    forms: dict[int, dict] = {}
    ws_forms = _sheet(wb, "ফর্ম")
    if ws_forms is not None:
        cols, rows = _table(ws_forms, ["নং", "ফর্মের নাম", "ধরন", "কেসের ধরন", "অবস্থা"])
        for r in rows:
            nos = parse_numbers(_cell(r, cols, "নং"))
            name = _cell(r, cols, "ফর্মের নাম")
            if nos and name:
                forms[nos[0]] = {"no": nos[0], "name": str(name).strip(), "type": str(_cell(r, cols, "ধরন") or "").strip(),
                                 "case_type": str(_cell(r, cols, "কেসের ধরন") or "").strip(),
                                 "state": str(_cell(r, cols, "অবস্থা") or "").strip()}
    form_by_name = {_norm(f["name"]): f["no"] for f in forms.values()}

    def form_refs(text) -> list[str]:
        if text is None or not str(text).strip():
            return []
        nums = parse_numbers(text)
        if nums and not re.search(r"[^\d\s,\-–০-৯]", str(text)):
            return [forms[n]["name"] if n in forms else f"ফর্ম {n}" for n in nums]
        parts = [p.strip() for p in re.split(r"[,;\n]", str(text)) if p.strip()]
        return parts

    cols, rows = _table(ws_fields, ["কী", "বাংলা নাম", "ইংরেজি নাম", "মানের ধরন", "দল", "কোন ফর্মে আছে"])
    if "কী" not in cols:
        raise SetupError('the "ঘর" sheet has no "কী" column')
    fields: dict[str, dict] = {}
    for r in rows:
        key = clean_key(_cell(r, cols, "কী"))
        if not key:
            continue
        fields[key] = {"key": key, "bn": str(_cell(r, cols, "বাংলা নাম") or "").strip(),
                       "en": str(_cell(r, cols, "ইংরেজি নাম") or "").strip(),
                       "kind": str(_cell(r, cols, "মানের ধরন") or "").strip(),
                       "group": str(_cell(r, cols, "দল") or "").strip(),
                       "forms": form_refs(_cell(r, cols, "কোন ফর্মে আছে"))}
    if not fields:
        raise SetupError('the "ঘর" sheet lists no fields')

    placed: dict[str, set[str]] = {}
    ws_placed = _sheet(wb, "বসানো ঘর")
    if ws_placed is not None:
        pcols, prows = _table(ws_placed, ["ঘর", "ফর্ম নং", "ফর্মের নাম"])
        for r in prows:
            key = clean_key(_cell(r, pcols, "ঘর"))
            if not key:
                continue
            fname = _cell(r, pcols, "ফর্মের নাম")
            if not fname:
                nos = parse_numbers(_cell(r, pcols, "ফর্ম নং"))
                fname = forms[nos[0]]["name"] if nos and nos[0] in forms else (f"ফর্ম {nos[0]}" if nos else "")
            placed.setdefault(key, set()).add(str(fname).strip())
    wb.close()

    for key, names in placed.items():
        f = fields.setdefault(key, {"key": key, "bn": "", "en": "", "kind": "", "group": "", "forms": []})
        f["forms"] = list(dict.fromkeys(f["forms"] + sorted(n for n in names if n)))
    usage_known = any(f["forms"] for f in fields.values())
    out_fields = []
    for f in fields.values():
        f["used"] = bool(f["forms"]) or not usage_known
        f.update(match_field(f))
        out_fields.append(f)
    return {"source_file": Path(filename or "LoanSuite_ফর্ম_ও_ঘর.xlsx").name,
            "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "usage_known": usage_known, "forms": sorted(forms.values(), key=lambda x: x["no"]),
            "fields": out_fields}


_SCOPE_BY_GROUP = [("জামিনদার", "guarantor"), ("সম্পত্তি", "tofsil")]


def _scope(group: str, key: str) -> str:
    if key.startswith("row."):
        return "dag"
    for g, s in _SCOPE_BY_GROUP:
        if group.startswith(g):
            return s
    return "case"


def match_field(f: dict) -> dict:
    """How the analyzer fills one of the user's fields: by its key, its name, or a label it reads."""
    entry = catalog.get(f["key"])
    how = "key"
    if entry is None:
        how = "name"
        for name in (f.get("bn"), f.get("en")):
            n = _norm(name)
            if not n:
                continue
            exact = [c for c in catalog.FIELDS if n in (_norm(c.bn), _norm(c.en))]
            if exact:
                entry = exact[0]
                break
            best = max(catalog.FIELDS, key=lambda c: max(difflib.SequenceMatcher(None, n, _norm(c.bn)).ratio(),
                                                          difflib.SequenceMatcher(None, n, _norm(c.en)).ratio()))
            r = max(difflib.SequenceMatcher(None, n, _norm(best.bn)).ratio(),
                    difflib.SequenceMatcher(None, n, _norm(best.en)).ratio())
            if r >= 0.86 and _scope(f.get("group", ""), f["key"]) == best.scope:
                entry = best
                break
    if entry is None:
        for name in (f.get("bn"), f.get("en")):
            m = match_label(name or "")
            if m and m[2] >= 0.9:
                entry = catalog.Field(f["key"], f.get("bn") or name, f.get("en") or name, f.get("kind") or "লেখা",
                                      f.get("group") or "", scope=_scope(f.get("group", ""), f["key"]),
                                      reads=(m[0],), status="theirs")
                how = "label"
                break
    if entry is None:
        return {"catalog_key": None, "match": "none", "source": "typed", "reads": [], "scope":
                _scope(f.get("group", ""), f["key"]), "combine": None, "deed": None, "script": None}
    return {"catalog_key": entry.key, "match": how, "source": entry.source, "reads": list(entry.reads),
            "scope": entry.scope, "combine": list(entry.combine) if entry.combine else None, "deed": entry.deed,
            "script": entry.script, "kind": f.get("kind") or entry.kind}


def profile_fields(profile: Optional[dict]) -> list[catalog.Field]:
    """The fields to fill: the user's own (used ones only) when their export was read, else the catalogue."""
    if not profile:
        return list(catalog.FIELDS)
    out = []
    for f in profile.get("fields", []):
        if not f.get("used"):
            continue
        base = catalog.get(f.get("catalog_key") or "")
        entry = catalog.Field(f["key"], f.get("bn") or (base.bn if base else f["key"]),
                              f.get("en") or (base.en if base else ""), f.get("kind") or (base.kind if base else "লেখা"),
                              f.get("group") or (base.group if base else ""), scope=f.get("scope", "case"),
                              source=f.get("source", "typed"), reads=tuple(f.get("reads") or ()),
                              status="theirs", papers=base.papers if base else "",
                              script=f.get("script"), combine=tuple(f["combine"]) if f.get("combine") else None,
                              deed=f.get("deed"))
        out.append(entry)
    return out


class ProfileStore:
    """The user's LoanSuite field list, kept in the analyzer's data folder."""

    def __init__(self, folder: Path):
        self.path = Path(folder) / "profile.json"

    def get(self) -> Optional[dict]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def save(self, profile: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(profile, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def clear(self) -> None:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


__all__ = ["SetupError", "ProfileStore", "read_book", "match_field", "profile_fields", "clean_key", "parse_numbers"]
