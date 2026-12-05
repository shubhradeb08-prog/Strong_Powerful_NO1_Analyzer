"""Loan file check: which fields a loan file needs, which are found, missing,
doubtful or different between documents, and whether amounts in figures
match the amounts written in words.

A loan file is usually several documents (NID card, application, sanction
letter). Values are only taken from fields the reader found on a page; the
document and field each value came from are always returned.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Optional

from ..domain.models import ConfidenceTier, DocumentResult, ExtractedField
from ..forms.fields import KNOWN_LABELS, _norm_label, match_label, to_ascii_digits
from .amount_words import number_to_words_bn, number_to_words_en, parse_amount, words_to_number

# ---- templates --------------------------------------------------------------------

def _f(key: str, required: bool = True, label: Optional[str] = None) -> dict:
    return {"key": key, "label": label or KNOWN_LABELS[key][0], "required": required}


BUILTIN_TEMPLATES: list[dict] = [
    {"id": "nid_card", "name": "National ID card", "builtin": True,
     "description": "Name in Bengali and English, father, mother, date of birth and NID number.",
     "fields": [_f("name_bn"), _f("name"), _f("father"), _f("mother"), _f("date_of_birth"), _f("nid")]},
    {"id": "loan_application", "name": "Loan application", "builtin": True,
     "description": "Applicant details, amount in figures and words, branch and date.",
     "fields": [_f("name", label="Applicant Name"), _f("father", False), _f("mother", False), _f("nid"),
                _f("date_of_birth", False), _f("mobile"), _f("address"), _f("occupation", False),
                _f("monthly_income", False), _f("loan_amount"), _f("amount_in_words"), _f("loan_purpose", False),
                _f("tenure", False), _f("account_no", False), _f("branch"), _f("date")]},
    {"id": "sanction_letter", "name": "Loan sanction letter", "builtin": True,
     "description": "Sanctioned amount, words, installment, interest rate, tenure.",
     "fields": [_f("name"), _f("account_no"), _f("loan_amount", label="Sanctioned Amount"), _f("amount_in_words"),
                _f("installment"), _f("interest_rate"), _f("tenure"), _f("branch"), _f("date")]},
    {"id": "loan_file", "name": "Complete loan file (NID + application)", "builtin": True,
     "description": "Everything a branch usually checks before sanction, across several documents.",
     "fields": [_f("name_bn", False), _f("name"), _f("father"), _f("mother"), _f("date_of_birth"), _f("nid"),
                _f("mobile"), _f("address"), _f("loan_amount"), _f("amount_in_words"), _f("installment", False),
                _f("guarantor", False), _f("branch"), _f("date")]},
]

_ID_RE = re.compile(r"^[a-z0-9_]{3,40}$")


class TemplateError(ValueError):
    pass


class TemplateStore:
    """Built-in templates plus the user's own, saved as JSON files in the data folder."""

    def __init__(self, folder: Path):
        self.folder = folder

    def list(self) -> list[dict]:
        out = [dict(t) for t in BUILTIN_TEMPLATES]
        if self.folder.exists():
            for p in sorted(self.folder.glob("*.json")):
                try:
                    out.append(json.loads(p.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    continue
        return out

    def get(self, template_id: str) -> dict:
        for t in self.list():
            if t["id"] == template_id:
                return t
        raise TemplateError(f"unknown template {template_id!r}")

    def create(self, name: str, fields: list[dict], description: str = "") -> dict:
        name = " ".join((name or "").split())[:80]
        if not name:
            raise TemplateError("give the template a name")
        clean = []
        for f in fields[:60]:
            label = " ".join(str(f.get("label") or "").split())[:60]
            key = f.get("key")
            if key and key not in KNOWN_LABELS:
                raise TemplateError(f"unknown field {key!r}")
            if not key and not label:
                continue
            if not key and (m := match_label(label)) and m[2] >= 0.9:
                key = m[0]
            clean.append({"key": key or "custom:" + label, "label": label or KNOWN_LABELS[key][0],
                          "required": bool(f.get("required", True))})
        if not clean:
            raise TemplateError("a template needs at least one field")
        base = re.sub(r"[^a-z0-9]+", "_", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()).strip("_") or "template"
        tid, n = f"my_{base}"[:36], 2
        existing = {t["id"] for t in self.list()}
        while tid in existing:
            tid, n = f"my_{base}"[:33] + f"_{n}", n + 1
        t = {"id": tid, "name": name, "builtin": False, "description": description[:200], "fields": clean}
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{tid}.json"
        with open(path, "x", encoding="utf-8") as fh:  # never overwrite
            json.dump(t, fh, ensure_ascii=False, indent=2)
        return t

    def delete(self, template_id: str) -> None:
        if any(t["id"] == template_id for t in BUILTIN_TEMPLATES):
            raise TemplateError("built-in templates cannot be deleted")
        if not _ID_RE.match(template_id):
            raise TemplateError("invalid template id")
        p = self.folder / f"{template_id}.json"
        if not p.exists():
            raise TemplateError(f"unknown template {template_id!r}")
        p.unlink()


# ---- merging fields across documents -------------------------------------------------
_TIER_RANK = {ConfidenceTier.HIGH: 3, ConfidenceTier.MEDIUM: 2, ConfidenceTier.UNKNOWN: 1, ConfidenceTier.LOW: 0}


def _same_key(f: ExtractedField, key: str, label: str) -> bool:
    if key.startswith("custom:"):
        return _norm_label(f.label) == _norm_label(label) or (
            len(_norm_label(label)) > 4 and _norm_label(label) in _norm_label(f.label))
    return f.key == key


def comparable(value: Optional[str]) -> str:
    v = unicodedata.normalize("NFC", to_ascii_digits(value or "")).casefold()
    v = re.sub(r"\b(md|mohammad|mohammed|muhammad|মোঃ|মো|মোহাম্মদ)\b\.?", "", v)
    return "".join(ch for ch in v if unicodedata.category(ch)[0] in "LMN")


@dataclass
class Found:
    doc: DocumentResult
    field: ExtractedField

    @property
    def score(self) -> tuple:
        f = self.field
        return ({True: 2, None: 1, False: 0}[f.valid], _TIER_RANK.get(f.tier, 0), bool(f.value))

    def as_source(self) -> dict:
        f = self.field
        return {"document_id": self.doc.document_id, "filename": self.doc.filename, "field_id": f.id,
                "page_index": f.page_index, "label_as_read": f.label, "value": f.value,
                "normalized_value": f.normalized_value, "valid": f.valid, "tier": f.tier.value,
                "warnings": f.warnings}


def check_loan_file(docs: list[DocumentResult], template: dict) -> dict:
    rows = []
    for tf in template["fields"]:
        key, label = tf["key"], tf["label"]
        found = [Found(d, f) for d in docs for f in d.fields if f.value and _same_key(f, key, label)]
        found.sort(key=lambda x: x.score, reverse=True)
        best = found[0] if found else None
        distinct = {}
        for x in found:
            distinct.setdefault(comparable(x.field.normalized_value or x.field.value), x)
        distinct.pop("", None)
        if best is None:
            status, note = ("missing" if tf["required"] else "not_found"), (
                "Required for this file but not found." if tf["required"] else "Not found (optional).")
        elif len(distinct) > 1:
            status, note = "conflict", "Different values in different places: " + "; ".join(
                f'"{x.field.value}" in {x.doc.filename}' for x in distinct.values())
        elif best.field.valid is False:
            status, note = "check", (best.field.warnings[0] if best.field.warnings else "Value failed its check.")
        elif best.field.tier == ConfidenceTier.LOW:
            status, note = "check", "Read with low confidence; compare with the page."
        else:
            status, note = "ok", None
        rows.append({"key": key, "label": label, "required": tf["required"], "status": status, "note": note,
                     "value": best.field.display_value if best else None,
                     "normalized_value": best.field.normalized_value if best else None,
                     "source": best.as_source() if best else None,
                     "others": [x.as_source() for x in found[1:6]]})
    amounts = [c for d in docs for c in amount_checks(d)]
    for c in amounts:  # an amount-in-words mismatch makes that template row need checking too
        if c["status"] == "mismatch":
            for r in rows:
                if r["key"] == "amount_in_words" and r["status"] == "ok":
                    r["status"], r["note"] = "check", "Amount in words does not match the figures."
    counts = {s: sum(r["status"] == s for r in rows) for s in ("ok", "check", "conflict", "missing", "not_found")}
    loan = next((r for r in rows if r["key"] == "loan_amount" and r["normalized_value"]), None)
    suggestions = {}
    if loan:
        amt = Decimal(loan["normalized_value"])
        suggestions = {"amount_in_words_en": number_to_words_en(amt), "amount_in_words_bn": number_to_words_bn(amt)}
    return {"template": {k: template[k] for k in ("id", "name")}, "documents": [
        {"document_id": d.document_id, "filename": d.filename, "status": d.status.value, "fields": len(d.fields)}
        for d in docs], "rows": rows, "amount_checks": amounts, "counts": counts,
        "ready": counts["missing"] == 0 and counts["conflict"] == 0 and counts["check"] == 0
        and not any(c["status"] in ("mismatch", "unreadable") for c in amounts),
        "suggestions": suggestions}


# ---- amount in figures vs words ---------------------------------------------------------
_WORDS_IN_LINE = re.compile(r"(?i)(?:in\s*words|amount\s+in\s+words|কথায়)\s*[:：\-]?\s*\)?\s*(.+)$")
_WORDS_ONLY = re.compile(r"(?i)^\(?\s*((?:taka\s+)?[a-z][a-z\s,\-]+?\s+only)\s*\)?\.?$|^\(?\s*(.+?\s+মাত্র)\s*\)?।?$")
_FIGURE_KEYS = {"loan_amount", "installment", "monthly_income"}


def _figures(doc: DocumentResult) -> list[dict]:
    out = []
    for f in doc.fields:
        if f.key in _FIGURE_KEYS or (f.value_type.value == "number" and re.search(r"(?i)amount|taka|টাকা|পরিমাণ", f.label)):
            if f.key in ("nid", "mobile", "account_no"):
                continue
            amt = parse_amount(f.value or "")
            if amt is not None:
                out.append({"label": f.label, "value": f.value, "amount": amt, "field_id": f.id,
                            "page_index": f.page_index, "y": f.bbox.y0 if f.bbox else None})
    return out


def _words_texts(doc: DocumentResult) -> list[dict]:
    out, seen = [], set()
    for f in doc.fields:
        if f.key == "amount_in_words" and f.value:
            out.append({"text": f.value, "page_index": f.page_index, "y": f.bbox.y0 if f.bbox else None,
                        "source": f.id})
            seen.update(x for x in (f.label_region_id, f.value_region_id) if x)
    for r in doc.all_regions():
        if not r.text or r.id in seen:
            continue
        m = _WORDS_IN_LINE.search(r.text)
        text = m.group(1) if m else None
        if text is None and (m2 := _WORDS_ONLY.match(r.text.strip())):
            text = m2.group(1) or m2.group(2)
        if text and words_to_number(text).value is not None or (m and text):
            out.append({"text": text.strip(" ()"), "page_index": r.page_index, "y": r.bbox.y0 if r.bbox else None,
                        "source": r.id})
    return out


def amount_checks(doc: DocumentResult) -> list[dict]:
    figures = _figures(doc)
    checks = []
    for w in _words_texts(doc):
        p = words_to_number(w["text"])
        item = {"document_id": doc.document_id, "filename": doc.filename, "page_index": w["page_index"],
                "words": w["text"], "words_amount": str(p.value) if p.value is not None else None,
                "read_as": [{"written": a, "understood": b} for a, b in p.read_as], "figure": None}
        if p.value is None:
            item.update(status="unreadable", note=f"Could not read the amount in words: {p.problem}.")
        elif not figures:
            item.update(status="no_figure", note="No amount in figures found to compare with.")
        else:
            same = [f for f in figures if f["amount"] == p.value]
            if same:
                fig = same[0]
                item.update(status="match", note="Figures and words agree.")
            else:
                def dist(f):
                    if f["page_index"] != w["page_index"] or f["y"] is None or w["y"] is None:
                        return 10.0 + abs(f["page_index"] - w["page_index"])
                    return abs(f["y"] - w["y"])
                fig = min(figures, key=dist)
                item.update(status="mismatch", note=(
                    f'Words say {p.value:,} but figures say {fig["amount"]:,} ("{fig["label"]}"). '
                    "Check both on the page."))
            item["figure"] = {"label": fig["label"], "value": fig["value"], "amount": str(fig["amount"]),
                              "field_id": fig["field_id"]}
        if p.read_as and item["status"] in ("match", "mismatch"):
            item["note"] += " Some words were misspelled or misread: " + ", ".join(
                f'"{a}" taken as "{b}"' for a, b in p.read_as) + "."
        checks.append(item)
    return checks


def merged_values(docs: Iterable[DocumentResult], template: Optional[dict] = None) -> tuple[dict[str, str], list[str]]:
    """key -> best value across documents, plus words for the loan amount and today's date.

    When the amount in words and the figures disagree, nothing derived from either is filled
    (a wrong amount on a bank form is worse than an empty box); a warning says why."""
    from datetime import date

    docs = list(docs)
    out: dict[str, str] = {}
    keys = [(f["key"], f["label"]) for f in template["fields"]] if template else []
    keys += [(k, v[0]) for k, v in KNOWN_LABELS.items() if k not in {x for x, _ in keys}]
    for key, label in keys:
        found = sorted((Found(d, f) for d in docs for f in d.fields if f.value and _same_key(f, key, label)),
                       key=lambda x: x.score, reverse=True)
        if found:
            out[key] = found[0].field.display_value
            if key.startswith("custom:"):
                out[label] = found[0].field.display_value
    warnings: list[str] = []
    amt = parse_amount(out.get("loan_amount", "")) if out.get("loan_amount") else None
    mismatches = [c for d in docs for c in amount_checks(d) if c["status"] == "mismatch"]
    if mismatches:
        out.pop("amount_in_words", None)
        warnings.append("The amount in words does not match the figures in "
                        + ", ".join(sorted({c["filename"] for c in mismatches}))
                        + ". Amount-in-words places were left empty; correct the document and fill again.")
    elif amt is not None:
        out.setdefault("amount_in_words", number_to_words_en(amt))
        out["amount_in_words_en"] = number_to_words_en(amt)
        out["amount_in_words_bn"] = number_to_words_bn(amt)
    from ..dates import fmt as fmt_date

    out["today"] = fmt_date(date.today().isoformat())
    return out, warnings
