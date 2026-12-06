"""Document library views for the dashboard: per-document summaries, totals and search.

Built from the stored results on this computer. Summaries hold no document text;
search returns short snippets around a match, only to the local app.
"""
from __future__ import annotations

import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

from .domain.models import UNREADABLE, ConfidenceTier, DocumentResult, Region, RegionType


def _needs_review(r: Region) -> bool:
    if r.human_verified:
        return False
    if r.text is None or r.text == UNREADABLE:
        return r.type != RegionType.IMAGE  # pictures have no text to check
    return r.tier in (ConfidenceTier.LOW, ConfidenceTier.UNKNOWN)


def summarize(res: DocumentResult) -> dict:
    regions = res.all_regions()
    text_regions = [r for r in regions if r.text and r.text != UNREADABLE]
    confs = [r.confidence for r in text_regions if r.confidence is not None]
    tiers = Counter(r.tier.value for r in text_regions)
    words = sum(len(r.text.split()) for r in text_regions)
    return {
        "document_id": res.document_id,
        "filename": res.filename,
        "media_type": res.media_type,
        "size_bytes": res.size_bytes,
        "status": res.status.value,
        "page_count": res.page_count,
        "created_at": res.created_at.isoformat(),
        "completed_at": res.completed_at.isoformat() if res.completed_at else None,
        "regions": len(regions),
        "text_regions": len(text_regions),
        "words": words,
        "needs_review": sum(1 for r in regions if _needs_review(r)),
        "verified": sum(1 for r in regions if r.human_verified),
        "fields": len(res.fields),
        "invalid_fields": sum(1 for f in res.fields if f.valid is False),
        "avg_confidence": round(sum(confs) / len(confs), 3) if confs else None,
        "tiers": {t: tiers.get(t, 0) for t in ("high", "medium", "low", "unknown")},
        "providers_used": res.providers_used,
        "uploaded_to_cloud": res.uploaded_to_cloud,
        "errors": len(res.errors),
    }


def stats(summaries: list[dict], now: Optional[datetime] = None, days: int = 14) -> dict:
    now = now or datetime.now(timezone.utc)
    today = now.date()
    per_day = Counter()
    for s in summaries:
        try:
            d = datetime.fromisoformat(s["created_at"]).astimezone(timezone.utc).date()
        except (TypeError, ValueError):
            continue
        if (today - d).days < days:
            per_day[d.isoformat()] += 1
    timeline = [{"date": (today - timedelta(days=i)).isoformat(),
                 "documents": per_day.get((today - timedelta(days=i)).isoformat(), 0)}
                for i in range(days - 1, -1, -1)]
    confs = [s["avg_confidence"] for s in summaries if s["avg_confidence"] is not None]
    kinds = Counter(_kind(s["media_type"]) for s in summaries)
    tiers = Counter()
    for s in summaries:
        tiers.update(s["tiers"])
    week_ago = today - timedelta(days=6)
    return {
        "documents": len(summaries),
        "pages": sum(s["page_count"] for s in summaries),
        "words": sum(s["words"] for s in summaries),
        "needs_review": sum(s["needs_review"] for s in summaries),
        "documents_to_review": sum(1 for s in summaries if s["needs_review"]),
        "verified": sum(s["verified"] for s in summaries),
        "fields": sum(s["fields"] for s in summaries),
        "invalid_fields": sum(s["invalid_fields"] for s in summaries),
        "failed": sum(1 for s in summaries if s["status"] == "failed"),
        "this_week": sum(t["documents"] for t in timeline if t["date"] >= week_ago.isoformat()),
        "avg_confidence": round(sum(confs) / len(confs), 3) if confs else None,
        "tiers": {t: tiers.get(t, 0) for t in ("high", "medium", "low", "unknown")},
        "by_kind": dict(kinds),
        "timeline": timeline,
    }


def _kind(media_type: str) -> str:
    if media_type == "application/pdf":
        return "pdf"
    if "word" in media_type:
        return "word"
    return "image" if media_type.startswith("image/") else "other"


def _norm(s: str) -> str:
    return unicodedata.normalize("NFC", s).casefold()


def search(results: Iterable[DocumentResult], query: str, limit: int = 50, snippet_chars: int = 60) -> list[dict]:
    """Case-insensitive search in file names and recognised text (Bengali and English)."""
    terms = [t for t in _norm(query).split() if t]
    if not terms:
        return []
    out = []
    for res in results:
        name_hit = all(t in _norm(res.filename) for t in terms)
        snippets, hits = [], 0
        for r in res.all_regions():
            if not r.text or r.text == UNREADABLE:
                continue
            nt = _norm(r.text)
            if all(t in nt for t in terms):
                hits += 1
                if len(snippets) < 3:
                    i = nt.find(terms[0])
                    a, b = max(0, i - snippet_chars), min(len(r.text), i + len(terms[0]) + snippet_chars)
                    snippets.append({"page_index": r.page_index, "region_id": r.id,
                                     "text": ("…" if a else "") + r.text[a:b] + ("…" if b < len(r.text) else "")})
        if name_hit or hits:
            out.append({"document_id": res.document_id, "filename": res.filename, "page_count": res.page_count,
                        "created_at": res.created_at.isoformat(), "name_match": name_hit, "matches": hits,
                        "snippets": snippets})
    out.sort(key=lambda d: (d["name_match"], d["matches"], d["created_at"]), reverse=True)
    return out[:limit]


