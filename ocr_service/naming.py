"""Suggest a file name from what a document says.

- Any document: its type (from the vault's categories) and its key detail: the subject line,
  the person's name, or the main heading, plus its date when one is printed.
- A circular / office order / notice: key topic + its own reference (স্মারক / সূত্র / Ref) number
  + issue date, and, when it forwards another body's circular (for example a Bangladesh Bank
  BRPD circular), that circular's number and date too.

Everything comes from text read on the page; each part says where it came from, and nothing is
renamed until the person accepts or edits the name.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from .domain.models import UNREADABLE, DocumentResult
from .forms.fields import parse_date, to_ascii_digits

# ---- dates ---------------------------------------------------------------------------------
_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10,
    "nov": 11, "dec": 12,
    "জানুয়ারি": 1, "জানুয়ারী": 1, "ফেব্রুয়ারি": 2, "ফেব্রুয়ারী": 2, "মার্চ": 3, "এপ্রিল": 4, "মে": 5, "জুন": 6,
    "জুলাই": 7, "আগস্ট": 8, "আগষ্ট": 8, "সেপ্টেম্বর": 9, "অক্টোবর": 10, "নভেম্বর": 11, "ডিসেম্বর": 12,
}
_MONTHS = {unicodedata.normalize("NFC", k): v for k, v in _MONTHS.items()}
_MONTH_RE = "|".join(sorted((re.escape(m) for m in _MONTHS), key=len, reverse=True))
_D_NUM = r"\d{1,2}[./-]\d{1,2}[./-]\d{4}"
_D_DMY = rf"\d{{1,2}}(?:st|nd|rd|th)?\s*(?:{_MONTH_RE})[,.]?\s*\d{{4}}"
_D_MDY = rf"(?:{_MONTH_RE})\.?\s*\d{{1,2}}(?:st|nd|rd|th)?,?\s*\d{{4}}"
DATE_RE = re.compile(rf"({_D_NUM}|{_D_DMY}|{_D_MDY})", re.I)


def read_date(s: str) -> Optional[str]:
    """The first Gregorian date in s, in the chosen date format made safe for file names (Bangla-calendar
    dates are skipped)."""
    for m in DATE_RE.finditer(s):
        t = m.group(1)
        if re.fullmatch(_D_NUM, t):
            iso, _ = parse_date(t)
        else:
            day = re.search(r"\d{1,2}(?=(?:st|nd|rd|th)?\s*[^\d\s])|(?<=\s)\d{1,2}(?=(?:st|nd|rd|th)?,?\s*\d{4})", t)
            year = re.search(r"\d{4}", t)
            mon = re.search(_MONTH_RE, t, re.I)
            iso = None
            if day and year and mon:
                mo = _MONTHS.get(mon.group(0).casefold()) or _MONTHS.get(mon.group(0))
                try:
                    from datetime import date

                    iso = date(int(year.group(0)), mo, int(day.group(0))).isoformat()
                except (ValueError, TypeError):
                    iso = None
        if iso:
            from .dates import for_file_name

            return for_file_name(iso)
    return None


# ---- what the text says --------------------------------------------------------------------
_CIRCULAR_WORDS = ["circular", "সার্কুলার", "পরিপত্র", "প্রজ্ঞাপন", "office order", "অফিস আদেশ", "notification",
                   "নির্দেশনা", "instruction circular", "circular letter", "প্রজ্ঞাপন", "আদেশ"]
_REF_LABEL = re.compile(
    r"(?:স্মারক\s*নং|স্মারক|সূত্র\s*নং|সূত্র|সুত্র|পত্র\s*নং|Memo\s*No|Ref(?:erence)?\s*No|Ref|Sarok\s*No|Our\s*Ref)"
    r"\s*[.:ঃ\-]*\s*", re.I)
_REF_VALUE = re.compile(r"([A-Za-zঀ-৿0-9()][A-Za-zঀ-৿0-9()\s./\-_]{2,70}?)"
                        r"(?=\s+(?:তারিখ|তাং|Date|dated)\b|\s{2,}|$)", re.I)
_SUBJECT = re.compile(r"^\s*(?:বিষয়|বিষয়|Subject|Sub)\s*[.:ঃ\-]+\s*(.+)$", re.I)
_DATE_LABEL = re.compile(r"(?:তারিখ|তাং|Date|Dated)\s*[.:ঃ\-]*\s*", re.I)

# Regulators and their circular-issuing departments
REGULATORS = [
    ("Bangladesh Bank", "BB", ["বাংলাদেশ ব্যাংক", "bangladesh bank"],
     ["BRPD", "DOS", "FEPD", "SMESPD", "ACSPD", "DFIM", "PSD", "BFIU", "DMD", "GBCSRD", "FID", "DCMPD", "SFD",
      "FICSD", "DBI", "DOR", "MPD", "PSSD", "DCM", "CPD", "FRTMD", "SD"]),
    ("Bangladesh Securities and Exchange Commission", "BSEC", ["bsec", "বিএসইসি", "securities and exchange commission",
                                                                "বাংলাদেশ সিকিউরিটিজ অ্যান্ড এক্সচেঞ্জ কমিশন"], []),
    ("National Board of Revenue", "NBR", ["national board of revenue", "জাতীয় রাজস্ব বোর্ড", "nbr"], []),
    ("Financial Institutions Division", "FID", ["financial institutions division", "আর্থিক প্রতিষ্ঠান বিভাগ"], []),
    ("Ministry of Finance", "MoF", ["ministry of finance", "অর্থ মন্ত্রণালয়"], []),
    ("Insurance Development and Regulatory Authority", "IDRA", ["idra", "বীমা উন্নয়ন ও নিয়ন্ত্রণ কর্তৃপক্ষ"], []),
    ("Microcredit Regulatory Authority", "MRA", ["microcredit regulatory authority", "মাইক্রোক্রেডিট রেগুলেটরি অথরিটি"], []),
]
_BN_DEPTS = {"বিআরপিডি": "BRPD", "ডস": "DOS", "এফইপিডি": "FEPD", "এসএমইএসপিডি": "SMESPD", "এসিএসপিডি": "ACSPD",
             "ডিএফআইএম": "DFIM", "পিএসডি": "PSD", "বিএফআইইউ": "BFIU", "ডিএমডি": "DMD", "জিবিসিএসআরডি": "GBCSRD",
             "এসএফডি": "SFD"}
_DEPTS = sorted({d for r in REGULATORS for d in r[3]} | set(_BN_DEPTS), key=len, reverse=True)
_REG_CIRC = re.compile(
    r"(?<![A-Za-zঀ-৿])(" + "|".join(re.escape(d) for d in _DEPTS) + r")\s*(?:\(?\s*[A-Za-zঀ-৿]{0,12}\s*\)?\s*)?"
    r"(?:Circular\s*Letter|Circular|সার্কুলার\s*লেটার|সার্কুলার|পরিপত্র)\s*(?:No|নং|নম্বর)?\s*[.:ঃ\-]*\s*(\d{1,4})", re.I)


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _lines(res: DocumentResult) -> list[str]:
    out = []
    for page in res.pages:
        regs = [r for r in page.regions if r.text and r.text != UNREADABLE]
        regs.sort(key=lambda r: (r.reading_order is None, r.reading_order or 0,
                                 r.bbox.y0 if r.bbox else 0, r.bbox.x0 if r.bbox else 0))
        for r in regs:
            out.extend(x for x in _nfc(r.text).split("\n") if x.strip())
    return out


def _clean_ref(s: str) -> str:
    s = " ".join(s.split()).strip(" .,:;-")
    return s


def own_reference(lines: list[str]) -> tuple[Optional[str], Optional[str]]:
    """(reference, date) of the document itself: the first স্মারক/সূত্র/Ref line, its date on the same
    or next line."""
    for i, ln in enumerate(lines[:40]):
        a = to_ascii_digits(ln)
        m = _REF_LABEL.search(a)
        if not m or _REG_CIRC.search(a[m.end():m.end() + 40]):
            continue
        rest = a[m.end():]
        v = _REF_VALUE.match(rest)
        if not v or not re.search(r"\d", v.group(1)):
            continue
        orig = _nfc(ln)[m.end():] if len(_nfc(ln)) == len(a) else rest  # keep Bengali digits as printed
        ref = _clean_ref(orig[v.start(1):v.end(1)])
        d = None
        dl = _DATE_LABEL.search(rest)
        if dl:
            d = read_date(rest[dl.end():])
        for nxt in lines[i + 1:i + 3]:
            if d:
                break
            n = to_ascii_digits(nxt)
            dl = _DATE_LABEL.search(n)
            if dl:
                d = read_date(n[dl.end():])
        return ref, d
    return None, None


def issue_date(lines: list[str]) -> Optional[str]:
    """The first labelled date (তারিখ / Date) near the top, else the first date at all."""
    for ln in lines[:30]:
        a = to_ascii_digits(ln)
        dl = _DATE_LABEL.search(a)
        if dl:
            d = read_date(a[dl.end():])
            if d:
                return d
    for ln in lines[:30]:
        d = read_date(to_ascii_digits(ln))
        if d:
            return d
    return None


def subject(lines: list[str]) -> Optional[str]:
    for i, ln in enumerate(lines[:60]):
        m = _SUBJECT.match(ln)
        if m:
            s = m.group(1).strip()
            if len(s) < 25 and i + 1 < len(lines) and not _SUBJECT.match(lines[i + 1]) \
                    and not re.match(r"^\s*(?:জনাব|প্রিয়|Dear|Sir|মহোদয়)", lines[i + 1]):
                s = s + " " + lines[i + 1].strip()  # subject wrapped onto the next line
            return s
    return None


def regulator_circular(lines: list[str], own_ref: Optional[str]) -> Optional[dict]:
    """A regulator's circular named in the text (for example BRPD Circular No. 12 dated 10-03-2026)."""
    text = to_ascii_digits(" ".join(lines))
    low = text.casefold()
    for m in _REG_CIRC.finditer(text):
        dept = _BN_DEPTS.get(m.group(1), m.group(1).upper())
        ref = f"{dept} Circular No. {int(m.group(2)):02d}"
        if own_ref and dept.casefold() in own_ref.casefold() and m.group(2) in own_ref:
            continue  # it is this document's own number
        reg = next((r for r in REGULATORS if dept in r[3]), None)
        if reg is None:
            reg = next((r for r in REGULATORS if any(a in low for a in r[2])), REGULATORS[0])
        after = text[m.end():m.end() + 60]
        d = None
        dl = re.search(r"(?:তারিখ|তাং|dated|date|,)\s*[.:ঃ\-]*\s*", after, re.I)
        if dl:
            d = read_date(after[dl.end():])
        return {"regulator": reg[0], "short": reg[1], "ref": ref, "date": d}
    return None


def is_circular(lines: list[str]) -> list[str]:
    head = _nfc(" ".join(lines[:25])).casefold()
    return [w for w in _CIRCULAR_WORDS if _nfc(w).casefold() in head]


def _short(s: str, words: int = 12, chars: int = 90) -> str:
    s = re.sub(r"[\"'“”‘’।]", "", " ".join(s.split()))
    out = " ".join(s.split()[:words])
    if len(out) > chars:
        out = out[:chars].rsplit(" ", 1)[0]
    return out.strip(" .,;:-")


_BAD = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]+')


def safe_name(name: str, ext: str = "", max_len: int = 150) -> str:
    """A file name Windows accepts: no \\ / : * ? " < > |, no trailing dot or space."""
    base = _BAD.sub("-", re.sub(r"\s*[:：]\s*", " - ", name))
    base = re.sub(r"\s*-\s*-+\s*", " - ", base)
    base = " ".join(base.split()).strip(" .-")[: max_len - len(ext)].strip(" .-")
    return (base or "document") + ext


def _nid_name(res: DocumentResult, ext: str) -> Optional[dict]:
    """NID card: "NID - <English name> - <ID number>" for the front, "NID back - <district> - issued <date>"
    for the back. The printed header ("গণপ্রজাতন্ত্রী বাংলাদেশ সরকার", the notice on the back) never names it."""
    from . import dates
    from .forms.nid_card import DISTRICTS, side_of

    side = side_of(res)
    if side is None:
        return None
    by_key: dict = {}
    for f in res.fields:
        by_key.setdefault(f.key, f)

    def val(k: str, suggested: bool = False) -> Optional[str]:
        f = by_key.get(k)
        if f is None:
            return None
        v = f.suggestion.value if suggested and f.suggestion else f.value
        return " ".join(v.split()) if v else None

    why: list[str] = []
    if side == "front":
        name = val("name", True)
        number = re.sub(r"\D", "", to_ascii_digits(val("nid") or ""))
        who = name.upper() if name else val("name_bn", True)
        pieces = ["NID", who, number if len(number) in (10, 13, 17) else None]
        why.append("This is the front of a National ID card.")
        if who:
            why.append(f'Name from the card: "{who}".')
        if pieces[2]:
            why.append(f"ID number read as {number}; check it against the card.")
        parts = {"type": "NID", "type_bn": "জাতীয় পরিচয়পত্র", "topic": who, "ref": pieces[2], "date": None,
                 "regulator": None}
        sure = "strong" if who and pieces[2] else "possible"
    else:
        address = val("address") or ""
        district = None
        for r in res.all_regions():  # the suggested spelling of the address lines finds the district best
            t = (r.suggestion.value if r.suggestion else "") + " " + (r.text or "")
            hits = [d for d in DISTRICTS if d in t]
            if hits and r.text and address and _nfc(r.text).strip() in _nfc(address):
                district = hits[-1]
        iso = None
        issued = val("date", True)
        if issued:
            iso = parse_date(issued)[0]
        when = dates.for_file_name(iso) if iso else None
        pieces = ["NID back", district, f"issued {when}" if when else None]
        why.append("This is the back of a National ID card (its printed notice and ঠিকানা were found).")
        if district:
            why.append(f"District from the address: {district}.")
        if when:
            why.append(f"Issue date (প্রদানের তারিখ) read as {when}; check it against the card.")
        parts = {"type": "NID back", "type_bn": "জাতীয় পরিচয়পত্র (পিছন)", "topic": district, "ref": None,
                 "date": when, "regulator": None}
        sure = "possible"
    name = " - ".join(p for p in pieces if p)
    return {"document_id": res.document_id, "current": res.filename, "name": safe_name(name, ext),
            "kind": "nid_front" if side == "front" else "nid_back", "parts": parts, "why": why, "strength": sure}


def suggest_name(res: DocumentResult, categories: list[dict]) -> dict:
    from .vault.suggest import _person, suggest

    lines = _lines(res)
    ext = ("." + res.filename.rsplit(".", 1)[1].lower()) if "." in res.filename else ""
    nid = _nid_name(res, ext)
    if nid:
        return nid
    why: list[str] = []
    parts: dict = {}
    circ_words = is_circular(lines)
    subj = subject(lines)
    ref, ref_date = own_reference(lines)
    date = ref_date or issue_date(lines)
    reg = regulator_circular(lines, ref)
    if reg and not ref and any(_REG_CIRC.search(to_ascii_digits(ln)) for ln in lines[:8]):
        ref, reg = f"{reg['short']} {reg['ref']}", None  # the regulator's own circular: its number is the reference
        date = date or None
    if reg and not ref_date and date and date == reg["date"]:
        date = None  # that date belongs to the regulator's circular, not to this one

    if circ_words or (ref and subj):
        kind = "circular"
        topic = None
        if subj:  # the regulator's circular date goes in brackets at the end, not in the topic
            topic = _short(re.sub(r"\s*(?:dated|তারিখ|তাং)\s*[.:ঃ\-]*\s*" + DATE_RE.pattern, "", subj, flags=re.I))
        if not topic and reg:
            topic = f"{reg['short']} {reg['ref']}"
        if not topic:
            topic = _short(next((ln for ln in lines[:10] if len(ln.split()) >= 3), "Circular"))
        pieces = [topic]
        if ref:
            pieces.append(ref if ref.split()[0] in {r[1] for r in REGULATORS} else f"Ref {ref}")
        if date:
            pieces.append(date)
        name = " - ".join(pieces)
        if reg and (not ref or reg["ref"].split()[0].casefold() not in ref.casefold()):
            name += f" ({reg['short']} {reg['ref']}" + (f" - {reg['date']}" if reg["date"] else "") + ")"
        parts = {"type": "Circular", "type_bn": "সার্কুলার / পরিপত্র", "topic": topic, "ref": ref, "date": date,
                 "regulator": reg}
        why.append("Circular words found: " + ", ".join(circ_words) + "." if circ_words else
                   "A reference number and a subject line are printed.")
        if subj:
            why.append(f'Topic from the subject line: "{_short(subj, 20, 160)}".')
        if ref:
            why.append(f'Reference (স্মারক/সূত্র) read as "{ref}".')
        if date:
            why.append(f"Issue date read as {date}.")
        else:
            why.append("The issue date could not be read clearly; add it if you need it.")
        if reg:
            why.append(f"Refers to {reg['regulator']} {reg['ref']}" + (f" dated {reg['date']}." if reg["date"] else "."))
        sure = "strong" if (topic and ref and date) else "possible"
    else:
        kind = "document"
        sug = suggest(res, categories)
        best = sug.get("best")
        tname = best["subcategory_name"] if best else None
        detail = _person(res) if best and best["category"] in ("identity", "loan", "banking", "education") else None
        detail = detail or (_short(subj) if subj else None)
        if not detail:
            head = next((ln for ln in lines[:8] if 2 <= len(ln.split()) <= 12 and not DATE_RE.search(ln)), None)
            detail = _short(head, 8, 60) if head else None
        personal = best is not None and best["category"] == "identity"  # a birth date does not name an ID card
        pieces = [p for p in (tname, detail, None if personal else date) if p]
        name = " - ".join(pieces) if pieces else res.filename.rsplit(".", 1)[0]
        parts = {"type": tname or "Document", "type_bn": best.get("subcategory_name") if best else None,
                 "topic": detail, "ref": ref, "date": date, "regulator": None}
        if best:
            why.append(f"Looks like a {tname} (words: {', '.join(best['matched_words'][:4])}).")
            parts["type_bn"] = next((s.get("name_bn") for c in categories if c["id"] == best["category"]
                                     for s in c["subcategories"] if s["id"] == best["subcategory"]), None)
        if detail:
            why.append(f'Key detail: "{detail}".')
        if date:
            why.append(f"Date read as {date}.")
        sure = "strong" if (best and best.get("strength") == "strong" and detail) else "possible"
    return {"document_id": res.document_id, "current": res.filename, "name": safe_name(name, ext),
            "kind": kind, "parts": parts, "why": why, "strength": sure}
