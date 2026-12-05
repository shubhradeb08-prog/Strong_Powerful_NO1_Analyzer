"""Suggest where a document belongs in the vault, from its own recognised text and fields.

Only words actually read on the document (or in its file name) count; every suggestion
returns the words that led to it, so the person can see why. Nothing is filed until the
person accepts it.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from ..domain.models import UNREADABLE, DocumentResult


def _norm(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", s).casefold().split())


def _hit(keyword: str, text: str) -> bool:
    k = _norm(keyword)
    if k.isascii() and len(k) <= 5:  # short English words must stand alone ("tin" is not in "continuity")
        return re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", text) is not None
    return k in text


def document_text(res: DocumentResult) -> str:
    parts = [r.text for r in res.all_regions() if r.text and r.text != UNREADABLE]
    return _norm(" ".join(parts))


def suggest(res: DocumentResult, categories: list[dict], top: int = 3) -> dict:
    text = document_text(res)
    name = _norm(res.filename.rsplit(".", 1)[0].replace("_", " ").replace("-", " "))
    found = {f.key for f in res.fields if f.key and f.value}
    scored = []
    for c in categories:
        for s in c["subcategories"]:
            words, score = [], 0.0
            for k in s.get("keywords", []):
                in_text, in_name = _hit(k, text), _hit(k, name)
                if in_text or in_name:
                    words.append(k)
                    score += 1.0 + min(len(k), 30) / 15
            fields = [f for f in s.get("fields", []) if f in found]
            score += 0.6 * len(fields)
            if score > 0 and words:  # fields alone are not enough: most papers have a name and a date
                scored.append({"category": c["id"], "category_name": c["name"], "subcategory": s["id"],
                               "subcategory_name": s["name"], "score": round(score, 2), "matched_words": words,
                               "matched_fields": fields})
    scored.sort(key=lambda x: -x["score"])
    best: Optional[dict] = scored[0] if scored else None
    if best:
        margin = best["score"] - (scored[1]["score"] if len(scored) > 1 else 0)
        best["strength"] = "strong" if best["score"] >= 3 and margin >= 1 else "possible"
    return {"document_id": res.document_id, "filename": res.filename, "best": best, "others": scored[1:top],
            "draft": _draft(res, best, categories)}


def _person(res: DocumentResult) -> Optional[str]:
    for key in ("name", "name_bn"):
        for f in res.fields:
            if f.key == key and f.value and f.value.strip():
                v = f.suggestion.value if f.suggestion and not f.human_verified else f.value  # likelier spelling
                return " ".join(v.split())[:60]
    return None


def _draft(res: DocumentResult, best: Optional[dict], categories: list[dict]) -> dict:
    """A ready-to-edit entry: guidance from the subcategory, the person's name in the title."""
    cid, sid = (best["category"], best["subcategory"]) if best else ("other", "general")
    sub = next(s for c in categories if c["id"] == cid for s in c["subcategories"] if s["id"] == sid)
    who = _person(res)
    title = f"{sub['name']} - {who}" if who else f"{sub['name']} - {res.filename}"
    return {"title": title[:120], "category": cid, "subcategory": sid, "document_id": res.document_id,
            "topics": list(sub.get("topics", [])), "how_to_use": sub.get("how", ""),
            "when_to_use": sub.get("when", ""), "notes": "", "tags": [], "valid_until": None}
