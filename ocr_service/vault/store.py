"""The documents vault: entries filed by category and subcategory, with key topics and
notes on how and when each paper is used.

Everything is kept on this computer in the data folder:
- `_vault/entries/<id>/v0001.json ...` every save is a new version; `latest.json` points to it.
- `_vault/custom/<category>__<subcategory>.json` the person's own subcategories (never overwritten).
An entry may point to an analysed document, or be a note on its own.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import unicodedata
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from .taxonomy import BUILTIN_CATEGORIES

_ENTRY_ID = re.compile(r"^[a-f0-9]{32}$")
_DOC_ID = re.compile(r"^[a-f0-9]{32}$")
_SLUG = re.compile(r"^[a-z0-9_]{2,40}$")


class VaultError(ValueError):
    pass


def _clean(s: Optional[str], n: int) -> str:
    return " ".join((s or "").split())[:n]


def _clean_block(s: Optional[str], n: int) -> str:
    """Keeps line breaks (notes are often lists)."""
    lines = [" ".join(x.split()) for x in (s or "").replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip()[:n]


def _list(xs: Optional[list[str]], n: int, each: int) -> list[str]:
    out: list[str] = []
    for x in xs or []:
        x = _clean(str(x), each)
        if x and x.casefold() not in {o.casefold() for o in out}:
            out.append(x)
    return out[:n]


def slug(text: str) -> str:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:40]


class EntryIn(BaseModel):
    title: str = ""
    category: str
    subcategory: str
    document_id: Optional[str] = None
    topics: list[str] = Field(default_factory=list)
    how_to_use: str = ""
    when_to_use: str = ""
    notes: str = ""
    tags: list[str] = Field(default_factory=list)
    valid_until: Optional[date] = None

    @field_validator("document_id")
    @classmethod
    def _doc(cls, v: Optional[str]) -> Optional[str]:
        v = (v or "").strip() or None
        if v is not None and not _DOC_ID.match(v):
            raise ValueError("invalid document id")
        return v


class SubcategoryIn(BaseModel):
    category: str = ""            # an existing category id, or empty to make a new category
    category_name: str = ""       # name of the new category
    name: str
    name_bn: str = ""
    topics: list[str] = Field(default_factory=list)
    how: str = ""
    when: str = ""


class VaultStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.entries_dir = self.folder / "entries"
        self.custom_dir = self.folder / "custom"

    # ---- categories -----------------------------------------------------------------

    def _custom(self) -> list[dict]:
        out = []
        if self.custom_dir.exists():
            for p in sorted(self.custom_dir.glob("*.json")):
                try:
                    out.append(json.loads(p.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    continue
        return out

    def categories(self) -> list[dict]:
        cats = [{**c, "builtin": True, "subcategories": [dict(s) for s in c["subcategories"]]}
                for c in BUILTIN_CATEGORIES]
        by_id = {c["id"]: c for c in cats}
        for s in self._custom():
            cid = s.get("category")
            if cid not in by_id:
                c = {"id": cid, "name": s.get("category_name") or cid, "name_bn": "", "builtin": False,
                     "subcategories": []}
                cats.insert(len(cats) - 1, c)  # keep "Other" last
                by_id[cid] = c
            sub = {k: s.get(k) for k in ("id", "name", "name_bn", "topics", "how", "when")}
            by_id[cid]["subcategories"].append({**sub, "keywords": [], "fields": [], "builtin": False})
        return cats

    def find(self, category: str, subcategory: str) -> tuple[dict, dict]:
        for c in self.categories():
            if c["id"] == category:
                for s in c["subcategories"]:
                    if s["id"] == subcategory:
                        return c, s
                raise VaultError(f"unknown subcategory {subcategory!r} in {c['name']}")
        raise VaultError(f"unknown category {category!r}")

    def add_subcategory(self, body: SubcategoryIn) -> dict:
        name = _clean(body.name, 80)
        if not name:
            raise VaultError("give the subcategory a name")
        cats = {c["id"]: c for c in self.categories()}
        if body.category:
            if body.category not in cats:
                raise VaultError(f"unknown category {body.category!r}")
            cid, cname = body.category, cats[body.category]["name"]
        else:
            cname = _clean(body.category_name, 60)
            if not cname:
                raise VaultError("choose a category or give a new category a name")
            cid = "my_" + (slug(cname) or "category")
            if cid in cats and cats[cid]["name"].casefold() != cname.casefold():
                cid = f"{cid[:36]}_{uuid.uuid4().hex[:3]}"
        taken = {s["id"] for s in cats[cid]["subcategories"]} if cid in cats else set()
        sid = "my_" + (slug(name) or "item")
        n = 2
        while sid in taken:
            sid, n = f"my_{slug(name)[:34] or 'item'}_{n}", n + 1
        rec = {"category": cid, "category_name": cname, "id": sid, "name": name, "name_bn": _clean(body.name_bn, 80),
               "topics": _list(body.topics, 20, 60), "how": _clean_block(body.how, 1000),
               "when": _clean_block(body.when, 1000)}
        self.custom_dir.mkdir(parents=True, exist_ok=True)
        with open(self.custom_dir / f"{cid}__{sid}.json", "x", encoding="utf-8") as fh:  # never overwrite
            json.dump(rec, fh, ensure_ascii=False, indent=2)
        return {**rec, "builtin": False}

    def delete_subcategory(self, category: str, subcategory: str) -> None:
        if not (_SLUG.match(category) and _SLUG.match(subcategory)):
            raise VaultError("invalid id")
        p = self.custom_dir / f"{category}__{subcategory}.json"
        if not p.exists():
            raise VaultError("only your own subcategories can be deleted")
        used = sum(1 for e in self.entries() if e["category"] == category and e["subcategory"] == subcategory)
        if used:
            raise VaultError(f"{used} vault entr{'y uses' if used == 1 else 'ies use'} it; move them first")
        p.unlink()

    # ---- entries ------------------------------------------------------------------

    def _dir(self, entry_id: str) -> Path:
        if not _ENTRY_ID.match(entry_id or ""):
            raise VaultError("invalid entry id")
        return self.entries_dir / entry_id

    def _write(self, entry: dict) -> dict:
        d = self._dir(entry["id"])
        d.mkdir(parents=True, exist_ok=True)
        n = len(list(d.glob("v*.json"))) + 1
        entry["version"] = n
        name = f"v{n:04d}.json"
        with open(d / name, "x", encoding="utf-8") as fh:  # every save is a new file
            json.dump(entry, fh, ensure_ascii=False, indent=2)
        tmp = d / "latest.tmp"
        tmp.write_text(json.dumps({"latest": name}), encoding="utf-8")
        os.replace(tmp, d / "latest.json")
        return entry

    def _clean_entry(self, body: EntryIn) -> dict:
        cat, sub = self.find(body.category, body.subcategory)
        title = _clean(body.title, 120) or sub["name"]
        return {"title": title, "category": cat["id"], "subcategory": sub["id"], "document_id": body.document_id,
                "topics": _list(body.topics, 30, 80), "how_to_use": _clean_block(body.how_to_use, 2000),
                "when_to_use": _clean_block(body.when_to_use, 2000), "notes": _clean_block(body.notes, 5000),
                "tags": _list(body.tags, 20, 40),
                "valid_until": body.valid_until.isoformat() if body.valid_until else None}

    def create(self, body: EntryIn, now: Optional[datetime] = None) -> dict:
        ts = (now or datetime.now(timezone.utc)).isoformat()
        entry = {"id": uuid.uuid4().hex, **self._clean_entry(body), "created_at": ts, "updated_at": ts}
        return self._write(entry)

    def update(self, entry_id: str, body: EntryIn, now: Optional[datetime] = None) -> dict:
        old = self.get(entry_id)
        entry = {"id": entry_id, **self._clean_entry(body), "created_at": old["created_at"],
                 "updated_at": (now or datetime.now(timezone.utc)).isoformat()}
        return self._write(entry)

    def get(self, entry_id: str) -> dict:
        d = self._dir(entry_id)
        p = d / "latest.json"
        if not p.exists():
            raise VaultError("vault entry not found")
        name = json.loads(p.read_text(encoding="utf-8"))["latest"]
        return json.loads((d / name).read_text(encoding="utf-8"))

    def history(self, entry_id: str) -> list[dict]:
        d = self._dir(entry_id)
        if not (d / "latest.json").exists():
            raise VaultError("vault entry not found")
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("v*.json"), reverse=True)]

    def delete(self, entry_id: str) -> None:
        """Takes the entry out of the vault. Its folder (versions and attached files) is moved to
        _removed, not erased, so nothing saved into the vault is lost by a wrong click."""
        d = self._dir(entry_id)
        if not d.exists():
            raise VaultError("vault entry not found")
        bin_ = self.folder / "_removed"
        bin_.mkdir(parents=True, exist_ok=True)
        shutil.move(str(d), str(bin_ / f"{entry_id}-{datetime.now(timezone.utc):%Y%m%d%H%M%S}"))

    # ---- files attached to an entry (filled formats, loan check workbooks, letters) ----------------

    MAX_FILE = 50 << 20
    FILE_TYPES = {".pdf", ".docx", ".xlsx", ".doc", ".xls", ".jpg", ".jpeg", ".png", ".txt", ".csv"}

    def _files_dir(self, entry_id: str) -> Path:
        self.get(entry_id)  # must exist
        return self._dir(entry_id) / "files"

    @staticmethod
    def safe_file_name(name: str) -> str:
        name = unicodedata.normalize("NFC", Path(name or "").name).strip()
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", name).strip(" .")
        return name[:150] or "file"

    def add_file(self, entry_id: str, name: str, data: bytes) -> dict:
        """Saves a file into the entry. An existing file is never replaced: a new name like "x (2).docx"
        is used instead."""
        if len(data) > self.MAX_FILE:
            raise VaultError("the file is larger than 50 MB")
        name = self.safe_file_name(name)
        stem, ext = os.path.splitext(name)
        if ext.lower() not in self.FILE_TYPES:
            raise VaultError(f"{ext or 'this'} files cannot be kept in the vault")
        d = self._files_dir(entry_id)
        d.mkdir(parents=True, exist_ok=True)
        n = 1
        while True:
            cand = name if n == 1 else f"{stem} ({n}){ext}"
            try:
                with open(d / cand, "xb") as fh:  # "x": fails if the name is taken
                    fh.write(data)
                break
            except FileExistsError:
                n += 1
        return self._file_info(d / cand)

    @staticmethod
    def _file_info(p: Path) -> dict:
        st = p.stat()
        return {"name": p.name, "size_bytes": st.st_size,
                "saved_at": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds")}

    def files(self, entry_id: str) -> list[dict]:
        d = self._dir(entry_id) / "files"
        if not d.exists():
            return []
        return sorted((self._file_info(p) for p in d.iterdir() if p.is_file()), key=lambda f: f["saved_at"],
                      reverse=True)

    def file_path(self, entry_id: str, name: str) -> Path:
        d = self._files_dir(entry_id)
        p = d / self.safe_file_name(name)
        if p.name != name or not p.is_file():
            raise VaultError("file not found")
        return p

    def entries(self) -> list[dict]:
        out = []
        if self.entries_dir.exists():
            for d in self.entries_dir.iterdir():
                if d.is_dir() and _ENTRY_ID.match(d.name):
                    try:
                        out.append(self.get(d.name))
                    except (OSError, ValueError, KeyError):
                        continue
        return sorted(out, key=lambda e: e["updated_at"], reverse=True)
