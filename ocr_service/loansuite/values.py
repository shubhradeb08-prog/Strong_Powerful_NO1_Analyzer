"""Values for a LoanSuite case, read from the analyzer's documents, in LoanSuite's own keys.

Each document is given a role: "borrower" (the default), "guarantor:N", "property:N" for a land
schedule's papers, or "property:N:baya1" .. "baya3" for its chain deeds. A land paper (khatian,
mutation order, tax receipt, deed) with no role goes to "property:1". A guarantor is never
guessed: the guarantor's papers have to be marked as such.

Values are typed the way LoanSuite wants them (amounts as digits, dates dd.mm.yyyy, land in
acres). Every value says how sure it is, which paper and field it came from, and why it needs
checking when it does. Nothing that was not on a paper is made up.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional

from ..domain.models import ConfidenceTier, DocumentResult, ExtractedField, RegionType
from ..forms.fields import parse_date, to_ascii_digits
from ..loan.amount_words import parse_amount
from ..loan.check import comparable
from . import catalog
from .catalog import Field

SURE_BY_TIER = {ConfidenceTier.HIGH: 95, ConfidenceTier.MEDIUM: 75, ConfidenceTier.UNKNOWN: 60,
                ConfidenceTier.LOW: 35}
SURE_ENOUGH = 80  # LoanSuite's "accept all sure" takes 80 % and above
LAND_KEYS = {"khatian_no", "old_khatian_no", "new_khatian_no", "mutation_case_no", "receipt_no", "holding_no",
             "dag_no", "deed_no", "mouza", "jl_no", "transfer_basis"}
ASCII_DIGIT_KEYS = {"land_jl_no", "trade_license", "sanction_ref_no"}  # codes typed in English digits
_ROLE = re.compile(r"^(borrower|guarantor:(\d{1,2})|property:(\d{1,2})(?::(baya[123]))?)$")


class RoleError(ValueError):
    pass


@dataclass
class Doc:
    doc: DocumentResult
    role: str  # borrower / guarantor / property
    n: int = 1
    deed: str = "main"  # for property papers: main or baya1..3

    @property
    def name(self) -> str:
        return self.doc.filename


def parse_role(role: Optional[str], doc: DocumentResult) -> Doc:
    r = (role or "").strip().lower()
    if not r:
        land = any(f.key in LAND_KEYS for f in doc.fields)
        return Doc(doc, "property" if land else "borrower")
    m = _ROLE.match(r)
    if not m:
        raise RoleError(f'unknown role "{role}": use borrower, guarantor:1, property:1 or property:1:baya1')
    if m.group(2):
        return Doc(doc, "guarantor", int(m.group(2)))
    if m.group(3):
        return Doc(doc, "property", int(m.group(3)), m.group(4) or "main")
    return Doc(doc, "borrower")


# ---- typing a value the way LoanSuite wants it ------------------------------------------------
def _digits(v: str) -> str:
    return re.sub(r"\D", "", to_ascii_digits(v))


def _bangla_letters(v: str) -> bool:
    return any("অ" <= ch <= "হ" or "ৎ" <= ch <= "য়" for ch in v)


def _latin_letters(v: str) -> bool:
    return bool(re.search(r"[A-Za-z]", v))


def _num(d: Decimal) -> str:
    s = format(d.normalize(), "f")
    return s if "." not in s else s.rstrip("0").rstrip(".")


def date_dots(text: str) -> tuple[Optional[str], Optional[str]]:
    iso, problem = parse_date(text or "")
    if not iso:
        return None, problem
    y, m, d = iso.split("-")
    return f"{d}.{m}.{y}", problem


def area_acres(text: str, default_unit: Optional[str] = None) -> tuple[Optional[Decimal], Optional[str]]:
    """'৪১ শতাংশ' -> 0.41 acres. Returns (acres, note)."""
    t = to_ascii_digits(text or "")
    m = re.search(r"(\d+(?:\.\d+)?)", t.replace(",", ""))
    if not m:
        return None, "no area figure"
    n = Decimal(m.group(1))
    low = t.casefold()
    if re.search(r"একর|acre", low):
        return n, None
    if re.search(r"শতাংশ|শতক|ডেসিমাল|decimal|dec\b", low) or default_unit == "decimal":
        return n / 100, None
    if default_unit == "acre":
        return n, None
    if re.search(r"বিঘা|কাঠা|bigha|katha|অযুতাংশ", low):
        return None, "area is not in decimals or acres; convert it by hand"
    return n / 100, "unit not written; taken as decimals (শতাংশ)"


def acres_text(a: Decimal) -> str:
    return str(a.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def normalise(kind: str, value: str) -> tuple[Optional[str], list[str]]:
    """(value as typed into LoanSuite, problems)."""
    v = " ".join((value or "").split())
    if not v:
        return None, ["empty"]
    if kind == "তারিখ":
        d, problem = date_dots(v)
        return (d, [problem] if problem else []) if d else (None, [f"date not understood ({problem})"])
    if kind == "টাকা":
        a = parse_amount(re.sub(r"(?i)(tk\.?|taka|টাকা|/-|৳)", " ", v).strip())
        return (_num(a), []) if a is not None else (None, ["amount not understood"])
    if kind in ("সংখ্যা", "শতাংশ"):
        m = re.search(r"\d+(?:\.\d+)?", to_ascii_digits(v).replace(",", ""))
        return (_num(Decimal(m.group(0))), []) if m else (None, ["no figure"])
    if kind == "এনআইডি":
        d = _digits(v)
        return d or None, ([] if len(d) in (10, 13, 17) else ["an NID has 10, 13 or 17 digits"])
    if kind == "মোবাইল":
        d = _digits(v)
        if d.startswith("880"):
            d = d[2:]
        return d or None, ([] if re.fullmatch(r"01\d{9}", d) else ["a mobile number has 11 digits starting 01"])
    if kind in ("টিআইএন", "হিসাব নং"):
        d = _digits(v)
        return d or None, ([] if d else ["no digits"])
    if kind == "জমির পরিমাণ":
        a, note = area_acres(v)
        return (acres_text(a), [note] if note else []) if a is not None else (None, [note or "area not understood"])
    return v, []


# ---- picking the best reading ----------------------------------------------------------------
@dataclass
class Cand:
    doc: Doc
    f: ExtractedField
    value: Optional[str]
    problems: list[str]
    sure: int

    def source(self) -> dict:
        return {"filename": self.doc.name, "document_id": self.doc.doc.document_id, "field_id": self.f.id,
                "page": self.f.page_index + 1, "label_as_read": self.f.label, "value_as_read": self.f.value}


def _script(v: Optional[str]) -> Optional[str]:
    if not v:
        return None
    bn, en = _bangla_letters(v), _latin_letters(v)
    return "bn" if bn and not en else "en" if en and not bn else None


def _cand(d: Doc, f: ExtractedField, kind: str, script: Optional[str], ascii_digits: bool = False) -> Cand:
    value, problems = normalise(kind, f.value or "")
    sure = SURE_BY_TIER.get(f.tier, 50)
    if f.valid is False:
        sure = min(sure, 40)
        problems = problems + [w for w in (f.warnings or []) if isinstance(w, str)]
    if problems:
        soft = all(p == "day and month could be swapped" for p in problems)
        sure = min(sure, 75 if soft else 60)
    if value is None:
        sure = min(sure, 30)
    if script == "bn" and value and not _bangla_letters(value):
        sure, problems = min(sure, 55), problems + ["found in English only; LoanSuite wants it in Bangla"]
    if script == "en" and value and not _latin_letters(value):
        sure, problems = min(sure, 55), problems + ["found in Bangla only; LoanSuite wants it in English"]
    if ascii_digits and value:
        value = to_ascii_digits(value)
    return Cand(d, f, value, problems, sure)


def _fields_of(docs: Iterable[Doc], key: str) -> list[tuple[Doc, ExtractedField]]:
    return [(d, f) for d in docs for f in d.doc.fields if f.key == key and (f.value or "").strip()]


def _result(entry: Field, index: Optional[int], cands: list[Cand], note: str = "") -> dict:
    out = {"key": entry.key, "bn": entry.bn, "en": entry.en, "kind": entry.kind, "group": entry.group,
           "scope": entry.scope, "index": index, "source": entry.source, "value": None, "sure": 0,
           "status": "missing", "note": note, "from": [], "others": []}
    if entry.source == "typed":
        out.update(status="type", note=note or "type this in LoanSuite; no paper gives it")
        return out
    cands = [c for c in cands if c.value]
    if not cands:
        if not note:
            out["note"] = f"not found on the papers given ({entry.papers})" if entry.papers else "not found"
        return out
    want = entry.script or ("bn" if entry.kind in ("লেখা", "বড় লেখা") else None)
    cands.sort(key=lambda c: (want is None or _script(c.value) in (want, None), c.sure), reverse=True)
    best = cands[0]
    other_script = [c for c in cands[1:] if _script(c.value) and _script(best.value)
                    and _script(c.value) != _script(best.value)]
    cands = [c for c in cands if c not in other_script]
    differing = [c for c in cands[1:] if comparable(c.value) != comparable(best.value)]
    out.update(value=best.value, sure=best.sure, from_=None)
    out.pop("from_")
    out["from"] = [best.source()] + [c.source() for c in cands[1:] if comparable(c.value) == comparable(best.value)]
    notes = list(dict.fromkeys(best.problems))
    if differing:
        out["status"] = "conflict"
        out["sure"] = min(best.sure, 50)
        out["others"] = [{"value": c.value, **c.source()} for c in differing]
        notes.append("the papers disagree: " + "; ".join(f'{c.doc.name} says "{c.value}"' for c in differing))
    else:
        out["status"] = "ok" if best.sure >= SURE_ENOUGH else "check"
    if other_script:
        out["also"] = [{"value": c.value, **c.source()} for c in other_script]
        notes.append("also written as " + "; ".join(f'"{c.value}" ({c.doc.name})' for c in other_script[:2]))
    if note:
        notes.insert(0, note)
    out["note"] = "; ".join(n for n in notes if n)
    return out


_DEED_IN_TEXT = re.compile(r"দলিল\s*(?:নং|নম্বর|no\.?)?\s*[:：]?\s*(\d+\s*/\s*\d+)", re.I)


def _combined(entry: Field, docs: list[Doc], index: Optional[int]) -> dict:
    no_key, date_key = entry.combine
    nos = _fields_of(docs, no_key)
    note = ""
    if not nos and entry.deed == "main":  # a mutation order names the deed it rests on
        for d, f in _fields_of(docs, "transfer_basis"):
            m = _DEED_IN_TEXT.search(to_ascii_digits(f.value or ""))
            if m:
                g = f.model_copy(update={"value": re.sub(r"\s+", "", m.group(1)), "valid": None})
                nos.append((d, g))
                note = "deed number taken from the mutation order's basis of transfer"
    dates = _fields_of(docs, date_key)
    cands = []
    for d, f in nos:
        c = _cand(d, f, "লেখা", None)
        c.value = re.sub(r"\s*/\s*", "/", to_ascii_digits(c.value or "")) or None
        same_doc_dates = [g for dd, g in dates if dd is d] or [g for _, g in dates]
        if same_doc_dates:
            dc = _cand(d, same_doc_dates[0], "তারিখ", None)
            if dc.value:
                c.value = f"{c.value}, তাং {dc.value}"
                c.sure = min(c.sure, dc.sure)
                c.problems += dc.problems
            else:
                c.problems.append("date not readable; add it as তাং dd.mm.yyyy")
                c.sure = min(c.sure, 60)
        else:
            c.problems.append("date not found; add it as তাং dd.mm.yyyy")
            c.sure = min(c.sure, 60)
        cands.append(c)
    return _result(entry, index, cands, note)


def _simple(entry: Field, docs: list[Doc], borrower_docs: list[Doc], index: Optional[int]) -> dict:
    cands: list[Cand] = []
    for read in entry.reads:
        pool = docs
        if read.startswith("borrower:"):
            read, pool = read.split(":", 1)[1], borrower_docs
        cands += [_cand(d, f, entry.kind, entry.script, entry.key in ASCII_DIGIT_KEYS) for d, f in _fields_of(pool, read)]
        if cands and any(c.value and not c.problems for c in cands):
            break  # a later key is only a fallback
    return _result(entry, index, cands)


# ---- the land schedule's dag table -------------------------------------------------------------
_BRS = re.compile(r"বি\.?\s?আর\.?\s?এস|বি\.?\s?এস\.?|বিএস|\bB\.?\s?R\.?\s?S\b|\bB\.?\s?S\b", re.I)
_SA = re.compile(r"এস\.?\s?এ\.?|আর\.?\s?এস\.?|সি\.?\s?এস\.?|\bS\.?\s?A\b|\bR\.?\s?S\b|\bC\.?\s?S\b", re.I)
_DAG_HEADER = re.compile(r"দাগ|\bdag\b|\bplot\b", re.I)
_HEADER_HINT = re.compile(r"শ্রেণি|শ্রেণী|পরিমাণ|class|area", re.I)
_TOTAL = re.compile(r"^\s*(মোট|সর্বমোট|total)\b", re.I)
_ROW = re.compile(r"^\s*(\d+(?:/\d+)?)\s+(.*?)\s*(\d+(?:\.\d+)?)\s*(শতাংশ|শতক|একর|decimal|acres?)?\s*$", re.I)


def khatian_kind(doc: DocumentResult) -> Optional[str]:
    for r in doc.all_regions():
        t = r.text or ""
        if re.search(r"খতিয়ান|khatian", t, re.I) and ":" not in t.split("খতিয়ান")[0]:
            if _BRS.search(t):
                return "brs"
            if _SA.search(t):
                return "sa"
    return None


def _unit(header: str) -> Optional[str]:
    if re.search(r"একর|acre", header, re.I):
        return "acre"
    if re.search(r"শতাংশ|শতক|decimal", header, re.I):
        return "decimal"
    return None


def dag_lines(doc: DocumentResult) -> list[dict]:
    """Rows of a dag table: from a table the reader found, else from lines under a 'দাগ নং ...' header."""
    rows: list[dict] = []
    for r in doc.all_regions():
        if r.type == RegionType.TABLE and r.table and r.table.cells:
            cells = r.table.cells
            head_i = next((i for i, row in enumerate(cells[:3]) if any(_DAG_HEADER.search(c or "") for c in row)), None)
            if head_i is None:
                continue
            head = [c or "" for c in cells[head_i]]
            col = lambda pat: next((j for j, c in enumerate(head) if re.search(pat, c, re.I)), None)  # noqa: E731
            jd, jc, ja = col(r"দাগ|dag|plot"), col(r"শ্রেণ|class"), col(r"পরিমাণ|area")
            unit = _unit(head[ja]) if ja is not None else None
            for row in cells[head_i + 1:]:
                dag = to_ascii_digits((row[jd] or "") if jd is not None and jd < len(row) else "").strip()
                if not re.fullmatch(r"\d+(?:/\d+)?", dag):
                    continue
                area = row[ja] if ja is not None and ja < len(row) else None
                rows.append({"dag": dag, "land_class": (row[jc] or "").strip() if jc is not None and jc < len(row)
                             else "", "area_text": area or "", "unit": unit, "region": r.id})
    if rows:
        return rows
    regions = sorted((r for r in doc.all_regions() if r.text), key=lambda r: (r.page_index, r.bbox.y0 if r.bbox else 0))
    unit, inside = None, False
    for r in regions:
        t = r.text.strip()
        if not inside:
            if _DAG_HEADER.search(t) and _HEADER_HINT.search(t) and ":" not in t:
                inside, unit = True, _unit(t)
            continue
        if _TOTAL.match(t) or ":" in t:
            inside = False
            continue
        m = _ROW.match(to_ascii_digits(t))
        if m:
            rows.append({"dag": m.group(1), "land_class": m.group(2).strip(),
                         "area_text": m.group(3) + (" " + m.group(4) if m.group(4) else ""), "unit": unit,
                         "region": r.id})
    return rows


def _split_dags(value: str) -> list[str]:
    return re.findall(r"\d+(?:/\d+)?", to_ascii_digits(value or ""))


def dag_rows(docs: list[Doc]) -> tuple[list[dict], list[str]]:
    """The schedule's dag table in LoanSuite's columns, merged across the schedule's papers."""
    rows: dict[str, dict] = {}
    notes: list[str] = []

    def row_for(dag: str) -> dict:
        return rows.setdefault(dag, {"row.khatian_sa": "", "row.khatian_brs": "", "row.mutation_khatian": "",
                                     "row.dag_sa": "", "row.dag_brs": "", "row.land_class": "", "row.area": "",
                                     "dag": dag, "from": [], "note": ""})

    mutations = []
    for d in docs:
        keys = {f.key for f in d.doc.fields}
        if "new_khatian_no" in keys or "mutation_case_no" in keys:
            mutations.append(d)
            continue
        lines = dag_lines(d.doc)
        kh = [f for f in d.doc.fields if f.key == "khatian_no" and f.value]
        kind = khatian_kind(d.doc)
        if not lines:
            lines = [{"dag": g, "land_class": "", "area_text": "", "unit": None, "region": f.id}
                     for f in d.doc.fields if f.key == "dag_no" for g in _split_dags(f.value)]
        for ln in lines:
            row = row_for(ln["dag"])
            khatian = to_ascii_digits(kh[0].value).strip() if kh else ""
            if kind in ("sa", "brs"):
                row[f"row.dag_{kind}"] = ln["dag"]
                if khatian:
                    row[f"row.khatian_{kind}"] = khatian
            else:
                row["note"] = "khatian type (SA/RS or BRS) not written on the paper; put the dag in the right column"
            if ln["land_class"]:
                row["row.land_class"] = ln["land_class"]
            if ln["area_text"]:
                a, note = area_acres(ln["area_text"], ln["unit"])
                if a is not None:
                    row["row.area"] = acres_text(a)
                if note:
                    row["note"] = "; ".join(x for x in (row["note"], note) if x)
            row["from"].append(d.name)
    for d in mutations:
        new = [f for f in d.doc.fields if f.key == "new_khatian_no" and f.value]
        dags = [g for f in d.doc.fields if f.key == "dag_no" for g in _split_dags(f.value)]
        if not new:
            continue
        nk = to_ascii_digits(new[0].value).strip()
        if not dags:
            notes.append(f"{d.name}: mutation khatian {nk} found but no dag numbers on it")
            continue
        for g in dags:
            match = next((r for r in rows.values() if g in (r["row.dag_sa"], r["row.dag_brs"], r["dag"])), None)
            if match is None:
                match = row_for(g)
                match["note"] = "only on the mutation order; put the dag in the SA/RS or BRS column"
            match["row.mutation_khatian"] = nk
            match["from"].append(d.name)
    return list(rows.values()), notes


# ---- the whole case ---------------------------------------------------------------------------
def case_values(documents: list[tuple[DocumentResult, Optional[str]]], fields: Optional[list[Field]] = None) -> dict:
    docs = [parse_role(role, d) for d, role in documents]
    fields = fields if fields is not None else catalog.FIELDS
    borrower = [d for d in docs if d.role == "borrower"]
    guarantors = sorted({d.n for d in docs if d.role == "guarantor"})
    if not guarantors and _fields_of(borrower, "guarantor"):
        guarantors = [1]
    properties = sorted({d.n for d in docs if d.role == "property"})

    out = {"documents": [{"filename": d.name, "document_id": d.doc.document_id, "role": d.role
                          + (f":{d.n}" if d.role != "borrower" else "") + (f":{d.deed}" if d.deed != "main" else "")}
                         for d in docs],
           "case": [], "guarantors": [], "tofsils": [], "to_type": [], "warnings": []}

    case_fields = [f for f in fields if f.scope == "case"]
    for f in case_fields:
        out["case"].append(_combined(f, borrower, None) if f.combine else _simple(f, borrower, borrower, None))
    for n in guarantors:
        gdocs = [d for d in docs if d.role == "guarantor" and d.n == n]
        vals = []
        for f in fields:
            if f.scope != "guarantor":
                continue
            entry = f if n == 1 else Field(**{**f.__dict__, "reads": tuple(r for r in f.reads if not r.startswith("borrower:"))})
            vals.append(_simple(entry, gdocs, borrower, n))
        out["guarantors"].append({"guarantor": n, "fields": vals})
    for n in properties:
        pdocs = [d for d in docs if d.role == "property" and d.n == n]
        main = [d for d in pdocs if d.deed == "main"]
        vals = []
        rows, notes = dag_rows(main)
        for f in fields:
            if f.scope != "tofsil":
                continue
            if f.deed and f.deed != "main":
                pool = [d for d in pdocs if d.deed == f.deed]
            else:
                pool = main or pdocs
            if f.source == "computed" and f.key == "land_total_area" or (
                    f.key not in catalog.BY_KEY and f.kind == "জমির পরিমাণ" and "total" in f.en.casefold()):
                vals.append(_total_area(f, n, rows, pool))
            elif f.combine:
                vals.append(_combined(f, pool, n))
            else:
                vals.append(_simple(f, pool, borrower, n))
        wanted = {f.key for f in fields if f.scope == "dag"}
        out["tofsils"].append({"tofsil": n, "fields": vals, "dag_rows": rows,
                               "dag_columns": [c.key for c in catalog.DAG_COLUMNS if not wanted or c.key in wanted],
                               "notes": notes})
    for group in (out["case"], *[g["fields"] for g in out["guarantors"]], *[t["fields"] for t in out["tofsils"]]):
        for v in group:
            if v["status"] in ("missing", "type"):
                out["to_type"].append({k: v[k] for k in ("key", "bn", "kind", "scope", "index", "status", "note")})
    vals = [v for v in out["case"]] + [v for g in out["guarantors"] for v in g["fields"]] + \
           [v for t in out["tofsils"] for v in t["fields"]]
    out["counts"] = {s: sum(1 for v in vals if v["status"] == s) for s in ("ok", "check", "conflict", "missing", "type")}
    for n in guarantors:
        if not any(d.role == "guarantor" and d.n == n for d in docs):
            out["warnings"].append(f"guarantor {n}'s name is from the application only; mark the guarantor's NID "
                                   f"as guarantor:{n} to fill the rest")
    if not guarantors and any(f.scope == "guarantor" for f in fields):
        out["warnings"].append("no guarantor papers marked; mark a guarantor's NID as guarantor:1 to fill those fields")
    return out


def _total_area(entry: Field, n: int, rows: list[dict], pool: list[Doc]) -> dict:
    areas = [Decimal(r["row.area"]) for r in rows if r.get("row.area")]
    res = {"key": entry.key, "bn": entry.bn, "en": entry.en, "kind": entry.kind, "group": entry.group,
           "scope": entry.scope, "index": n, "source": "computed", "value": None, "sure": 0, "status": "missing",
           "note": "", "from": [], "others": []}
    stated = []
    for d, f in _fields_of(pool, "land_area"):
        a, _ = area_acres(f.value or "")
        if a is not None:
            stated.append((a, d.name))
    if areas:
        total = sum(areas, Decimal(0))
        res.update(value=acres_text(total), sure=90, status="computed",
                   note="LoanSuite adds this up from the dag rows itself; shown to check the papers")
        off = [(a, nm) for a, nm in stated if abs(a - total) > Decimal("0.0001")]
        if off:
            res["status"], res["sure"] = "conflict", 50
            res["note"] = "dag rows add up to " + acres_text(total) + " acres but " + "; ".join(
                f"{nm} says {acres_text(a)}" for a, nm in off)
    elif stated:
        res.update(value=acres_text(stated[0][0]), sure=70, status="check",
                   note=f"no dag rows read; total as written on {stated[0][1]}")
    else:
        res["note"] = "no dag rows or total land read"
    return res


def flat_values(result: dict) -> dict[str, str]:
    """key -> value for the case and the first guarantor and schedule (for a quick look)."""
    out = {v["key"]: v["value"] for v in result["case"] if v["value"]}
    for g in result["guarantors"][:1]:
        out.update({v["key"]: v["value"] for v in g["fields"] if v["value"]})
    for t in result["tofsils"][:1]:
        out.update({v["key"]: v["value"] for v in t["fields"] if v["value"]})
    return out


__all__ = ["RoleError", "case_values", "dag_rows", "dag_lines", "normalise", "area_acres", "date_dots",
           "khatian_kind", "flat_values", "parse_role"]
