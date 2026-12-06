"""AI bridge without API keys: the person takes the page picture and a prompt to an AI chat site
(Claude, Gemini, ChatGPT, Grok or Perplexity) under their own account, pastes the answer back, and the
answers are compared field by field with each other and with what the app read.

Nothing here sends anything anywhere. AI answers are never applied on their own: the person accepts them.
"""
from __future__ import annotations

import json
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from .domain.models import DocumentResult
from .forms.fields import KNOWN_LABELS, match_label, parse_date, to_ascii_digits
from .forms.nid import NAME_KEYS, _from_english, distance, is_nid

AIS: dict[str, dict[str, str]] = {
    "claude": {"name": "Claude", "url": "https://claude.ai/new"},
    "gemini": {"name": "Gemini", "url": "https://gemini.google.com/app"},
    "chatgpt": {"name": "ChatGPT", "url": "https://chatgpt.com/"},
    "grok": {"name": "Grok", "url": "https://grok.com/"},
    "perplexity": {"name": "Perplexity", "url": "https://www.perplexity.ai/"},
}

NID_KEYS = ["name_bn", "name", "father", "mother", "spouse", "date_of_birth", "nid"]
_NID_HINTS = {
    "name_bn": "নাম: the Bengali name",
    "name": "Name: the English name, as printed",
    "father": "পিতা",
    "mother": "মাতা",
    "spouse": "স্বামী or স্ত্রী, null when not printed",
    "date_of_birth": "Date of Birth, as printed, e.g. 05 Mar 1990",
    "nid": "ID NO / NID No, digits only",
}
MAX_ANSWERS = 12
MAX_ANSWER_CHARS = 20000


def _label(key: str) -> str:
    return KNOWN_LABELS.get(key, [key])[0]


def is_id_card(res: DocumentResult) -> bool:
    return any(is_nid(p, res.fields) for p in res.pages)


def wanted_keys(res: DocumentResult) -> list[str]:
    if is_id_card(res):
        return list(NID_KEYS)
    seen: list[str] = []
    for f in res.fields:
        if f.key and f.key not in seen and f.value_type != "checkbox":
            seen.append(f.key)
    return seen


def build_prompt(res: DocumentResult, ai: str) -> str:
    keys = wanted_keys(res)
    card = is_id_card(res)
    what = "a scanned Bangladesh National ID card (NID)" if card else "a scanned document"
    lines = [
        f"The attached picture is {what}. Read ONLY the attached picture.",
        "Copy each item exactly as it is printed. Do not guess, correct, translate or complete anything.",
        "Write Bengali in Unicode Bengali (not SutonnyMJ or Bijoy). Keep prefixes such as মোঃ, মোছাঃ, মৃত, "
        "শেখ exactly as printed.",
        'If a letter cannot be read, write [?] in its place (for example "আ[?]জুল"). '
        "If an item is not in the picture, write null.",
    ]
    if ai == "perplexity":
        lines.append("Do not search the web: this is a private document and the answer is only in the picture.")
    lines.append("Answer with only this JSON and nothing else:")
    obj: dict[str, Any] = {}
    for k in keys:
        obj[k] = _NID_HINTS.get(k, _label(k))
    if not card:
        obj["text"] = "the whole text of the picture, line by line"
    obj["unsure"] = ["the keys you were not sure about"]
    lines.append(json.dumps(obj, ensure_ascii=False, indent=1))
    return "\n".join(lines)


# ---------- reading an answer ----------

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S | re.I)


def _json_part(text: str) -> Optional[dict]:
    tries = [m.group(1) for m in _FENCE.finditer(text)]
    a, b = text.find("{"), text.rfind("}")
    if a != -1 and b > a:
        tries.append(text[a:b + 1])
    for t in tries:
        t = t.replace("“", '"').replace("”", '"').replace("’", "'")
        t = re.sub(r",\s*([}\]])", r"\1", t)  # trailing commas
        try:
            v = json.loads(t)
        except ValueError:
            continue
        if isinstance(v, dict):
            return v
    return None


def _key_for(name: str, allowed: list[str]) -> Optional[str]:
    low = name.lower()
    if "name" in low or "নাম" in low:
        if any(w in low for w in ("bangla", "bengali", "বাংলা")):
            return "name_bn"
        if "english" in low or "ইংরেজি" in low:
            return "name"
    n = name.strip().strip("*_#`\"' ").lower().replace(" ", "_")
    if n in allowed or n in ("text", "unsure"):
        return n
    alias = {"bangla_name": "name_bn", "bengali_name": "name_bn", "name_bangla": "name_bn", "english_name": "name",
             "name_en": "name", "dob": "date_of_birth", "birth_date": "date_of_birth", "id_no": "nid",
             "nid_no": "nid", "id_number": "nid", "husband": "spouse", "wife": "spouse"}.get(n)
    if alias:
        return alias
    m = match_label(name.strip().strip("*_#`\"' "))
    return m[0] if m else None


def _clean(v: Any) -> Optional[str]:
    if v is None or isinstance(v, (dict, list)):
        return None
    s = " ".join(unicodedata.normalize("NFC", str(v)).split()).strip(" ,;")
    if not s or s.lower() in ("null", "none", "n/a", "-", "not found", "not printed"):
        return None
    return s[:300]


def parse_answer(text: str, keys: list[str]) -> dict[str, Any]:
    """Field values from a pasted AI answer: the JSON asked for, or "Label: value" lines when the AI
    answered in plain text. Returns {"fields": {key: value}, "unsure": [...], "text": str|None, "how": ...}."""
    out: dict[str, Any] = {"fields": {}, "unsure": [], "text": None, "how": "json"}
    obj = _json_part(text)
    if obj is None:
        out["how"] = "lines"
        obj = {}
        for line in text.splitlines():
            line = line.replace("**", "").replace("__", "")
            m = re.match(r"^\s*[-*•]?\s*([^:：]{1,40}?)\s*[:：]\s*(.+?)\s*$", line)
            if m:
                obj.setdefault(m.group(1), m.group(2))
    for name, v in obj.items():
        k = _key_for(str(name), keys)
        if k is None:
            continue
        if k == "unsure":
            out["unsure"] = [str(x) for x in v] if isinstance(v, list) else []
        elif k == "text":
            out["text"] = str(v)[:MAX_ANSWER_CHARS] if v else None
        elif k not in out["fields"]:
            out["fields"][k] = _clean(v)
    return out


# ---------- comparing ----------

def _norm(key: str, v: str) -> str:
    v = unicodedata.normalize("NFC", v)
    if key == "nid" or key == "mobile":
        return re.sub(r"\D", "", to_ascii_digits(v))
    if key in ("date_of_birth", "date"):
        iso = parse_date(v)[0]
        if iso:
            return iso
    v = re.sub(r"[\s.:;,'`-]+", " ", v).strip()
    return v.casefold()


def _valid(key: str, v: str) -> Optional[bool]:
    if key == "nid":
        return len(re.sub(r"\D", "", to_ascii_digits(v))) in (10, 13, 17)
    if key == "mobile":
        return len(re.sub(r"\D", "", to_ascii_digits(v))) in (11, 13)
    if key in ("date_of_birth", "date"):
        return parse_date(v)[0] is not None
    return None


def new_answer(ai: str, text: str, keys: list[str]) -> dict[str, Any]:
    parsed = parse_answer(text, keys)
    return {"id": uuid.uuid4().hex[:12], "ai": ai, "ai_name": AIS.get(ai, {}).get("name", ai.title()),
            "added_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "raw": text[:MAX_ANSWER_CHARS], **parsed}


def compare(res: DocumentResult, answers: list[dict[str, Any]]) -> dict[str, Any]:
    """Field-by-field comparison. Each value scores: one point per AI giving it, half a point for the app's
    own reading and half for the app's suggestion, half for passing the format check (ID digit count, a real
    date) or minus one for failing it, half for a Bengali name that matches the English name; minus half
    for a [?]. The highest score is proposed. Nothing is applied here."""
    keys = wanted_keys(res)
    for a in answers:
        for k in a.get("fields", {}):
            if k not in keys:
                keys.append(k)
    fields = {f.key: f for f in res.fields if f.key}
    rows = []
    chosen_en: Optional[str] = None
    order = sorted(keys, key=lambda k: k != "name")  # English name first: it checks the Bengali one
    for key in order:
        f = fields.get(key)
        cands: dict[str, dict[str, Any]] = {}

        def add(value: Optional[str], source: str, weight: float) -> None:
            if not value:
                return
            n = _norm(key, value)
            if not n:
                return
            c = cands.setdefault(n, {"value": value, "sources": [], "score": 0.0, "ai_votes": 0})
            c["sources"].append(source)
            c["score"] += weight
            if source not in ("app reading", "app suggestion"):
                c["ai_votes"] += 1

        ocr = f.value if f else None
        if f is not None and f.human_verified:
            add(ocr, "checked by you", 3.0)
        else:
            add(ocr, "app reading", 0.5)
        add(f.suggestion.value if f is not None and f.suggestion else None, "app suggestion", 0.5)
        per_ai = {}
        for a in answers:
            v = a.get("fields", {}).get(key)
            per_ai[a["id"]] = v
            if v:
                add(v, a.get("ai_name", a.get("ai", "AI")), 1.0)
                if key in a.get("unsure", []) and _norm(key, v) in cands:
                    cands[_norm(key, v)]["score"] -= 0.25
        for c in cands.values():
            why = []
            ok = _valid(key, c["value"])
            if ok is True:
                c["score"] += 0.5
            elif ok is False:
                c["score"] -= 1.0
                why.append("fails the format check")
            if "[?]" in c["value"]:
                c["score"] -= 0.5
                why.append("has unread letters")
            if key == "name_bn" and chosen_en:
                spelled = _from_english(c["value"], chosen_en)
                if spelled and _norm(key, spelled) == _norm(key, c["value"]):
                    c["score"] += 0.5
                    why.append("matches the English name")
            c["notes"] = why
        best = max(cands.values(), key=lambda c: (c["score"], c["ai_votes"]), default=None)
        n_ai = sum(1 for a in answers if a.get("fields", {}).get(key))
        if best is None:
            status, reason = "missing", "No answer gave this item."
        elif not answers:
            status, reason = "waiting", "No AI answer yet; this is what the app read."
        else:
            others = sorted((c["score"] for c in cands.values() if c is not best), reverse=True)
            close = bool(others) and best["score"] - others[0] < 0.5
            app_too = any(x in best["sources"] for x in ("app reading", "app suggestion", "checked by you"))
            if (best["ai_votes"] >= 2 or (best["ai_votes"] >= 1 and app_too)) and not close:
                status = "agreed"
            elif close:
                status = "conflict"
            else:
                status = "single"
            reason = f"Given by {', '.join(best['sources'])}"
            if n_ai:
                reason += f" ({best['ai_votes']} of {n_ai} AI answers)"
            if best["notes"]:
                reason += "; " + ", ".join(best["notes"])
            if status == "conflict":
                reason += ". Answers disagree: check the card or ask another AI."
            elif status == "agreed" and best["ai_votes"] == 1:
                reason += ". The AI and the app read it the same way."
            elif status == "single" and n_ai < 2:
                reason += ". Only one AI answer so far: ask a second AI to confirm."
            if key in NAME_KEYS and ocr and best["value"] != ocr:
                d = distance(_norm(key, ocr), _norm(key, best["value"]))
                if d > max(4, len(best["value"]) * 0.6):
                    reason += " It is very different from what the app read."
        if key == "name" and best is not None:
            chosen_en = best["value"]
        rows.append({
            "key": key, "label": f.label if f else _label(key), "field_id": f.id if f else None,
            "app_reading": ocr, "app_suggestion": f.suggestion.value if f is not None and f.suggestion else None,
            "human_verified": bool(f and f.human_verified), "answers": per_ai,
            "chosen": best["value"] if best else None, "score": round(best["score"], 2) if best else 0,
            "status": status, "why": reason,
            "options": sorted(({"value": c["value"], "sources": c["sources"], "score": round(c["score"], 2)}
                               for c in cands.values()), key=lambda o: -o["score"]),
        })
    rows.sort(key=lambda r: keys.index(r["key"]))
    return {"rows": rows, "answers": [{k: a[k] for k in ("id", "ai", "ai_name", "added_at", "how", "fields")}
                                      for a in answers],
            "advice": _advice(rows, answers)}


def _advice(rows: list[dict], answers: list[dict]) -> str:
    if not answers:
        return "Pick an AI, give it the picture and the prompt, then paste its answer here."
    bad = [r["label"] for r in rows if r["status"] in ("conflict", "single") and not r["human_verified"]]
    if not bad:
        return "All items agree. Check them against the card once, then press Use these values."
    if len(answers) < 2:
        return "Ask a second AI the same question so the answers can be compared."
    return "Still unsure about: " + ", ".join(bad) + ". Ask another AI, or type what you see on the card."
