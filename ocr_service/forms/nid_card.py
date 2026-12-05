"""What is printed the same on every Bangladeshi NID card, used to check what the reader made of it.

Front: the header lines ("গণপ্রজাতন্ত্রী বাংলাদেশ সরকার", "Government of the People's Republic of Bangladesh",
"NATIONAL ID CARD / জাতীয় পরিচয় পত্র"). Back: the notice "এই কার্ডটি গণপ্রজাতন্ত্রী বাংলাদেশ সরকারের সম্পত্তি…",
"প্রদানকারী কর্তৃপক্ষের স্বাক্ষর", "প্রদানের তারিখ", and the address under "ঠিকানা".

- A line that is clearly one of the printed sentences gets the printed wording as a suggestion.
- On the back, the address lines become one "ঠিকানা" field. Address words, district names and name words
  one or two letters off get a suggested spelling, and the issue date gets a suggested reading when the
  slashes were lost.
- Marks left of a front label (the holder's signature is printed there) are offered for removal.

Nothing is changed by itself: each suggestion is applied only when the person presses Use.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from difflib import SequenceMatcher
from typing import Optional

from ..domain.models import ConfidenceTier, ExtractedField, FieldSuggestion, Page, Region, RegionType, TextCandidate
from .fields import to_ascii_digits
from .nid import NAME_WORDS, NID_ORDER, distance, is_nid, nearest_name_word

FRONT_TEXT = ["গণপ্রজাতন্ত্রী বাংলাদেশ সরকার", "Government of the People's Republic of Bangladesh",
              "NATIONAL ID CARD", "জাতীয় পরিচয় পত্র"]
BACK_NOTICE = ("এই কার্ডটি গণপ্রজাতন্ত্রী বাংলাদেশ সরকারের সম্পত্তি। কার্ডটি ব্যবহারকারী ব্যতীত অন্য কোথাও পাওয়া গেলে "
               "নিকটস্থ পোস্ট অফিসে জমা দেবার জন্য অনুরোধ করা হলো।")
BACK_NOTICE_LINES = ["এই কার্ডটি গণপ্রজাতন্ত্রী বাংলাদেশ সরকারের সম্পত্তি। কার্ডটি ব্যবহারকারী ব্যতীত অন্য",
                     "কোথাও পাওয়া গেলে নিকটস্থ পোস্ট অফিসে জমা দেবার জন্য অনুরোধ করা হলো।"]
BACK_ISSUER = "প্রদানকারী কর্তৃপক্ষের স্বাক্ষর প্রদানের তারিখ:"
BACK_TEXT = [BACK_NOTICE, BACK_ISSUER]

DISTRICTS = (
    "ঢাকা ফরিদপুর গাজীপুর গোপালগঞ্জ কিশোরগঞ্জ মাদারীপুর মানিকগঞ্জ মুন্সীগঞ্জ নারায়ণগঞ্জ নরসিংদী রাজবাড়ী শরীয়তপুর "
    "টাঙ্গাইল বাগেরহাট চুয়াডাঙ্গা যশোর ঝিনাইদহ খুলনা কুষ্টিয়া মাগুরা মেহেরপুর নড়াইল সাতক্ষীরা বগুড়া জয়পুরহাট নওগাঁ "
    "নাটোর চাঁপাইনবাবগঞ্জ পাবনা রাজশাহী সিরাজগঞ্জ দিনাজপুর গাইবান্ধা কুড়িগ্রাম লালমনিরহাট নীলফামারী পঞ্চগড় রংপুর "
    "ঠাকুরগাঁও হবিগঞ্জ মৌলভীবাজার সুনামগঞ্জ সিলেট বরগুনা বরিশাল ভোলা ঝালকাঠি পটুয়াখালী পিরোজপুর বান্দরবান "
    "ব্রাহ্মণবাড়িয়া চাঁদপুর চট্টগ্রাম কুমিল্লা কক্সবাজার ফেনী খাগড়াছড়ি লক্ষ্মীপুর নোয়াখালী রাঙ্গামাটি জামালপুর "
    "ময়মনসিংহ নেত্রকোণা শেরপুর").split()
ADDRESS_WORDS = (
    "ঠিকানা বাসা হোল্ডিং গ্রাম রাস্তা ডাকঘর উপজেলা জেলা থানা সদর সিটি কর্পোরেশন পৌরসভা ইউনিয়ন ওয়ার্ড মৌজা মহল্লা "
    "কক্ষ রোড লেন বাড়ি বিল্ডিং তলা ফ্ল্যাট বাজার পাড়া মোড় পোস্ট কোড নগর পূর্ব পশ্চিম উত্তর দক্ষিণ মসজিদ কলোনি এলাকা "
    "সড়ক মঞ্জিল ভবন হাউজিং টাওয়ার আবাসিক বাইপাস নতুন পুরাতন").split()
ADDRESS_LABELS = ["বাসা/হোল্ডিং:", "গ্রাম/রাস্তা:", "মৌজা/মহল্লা:", "ইউনিয়ন/ওয়ার্ড:", "ডাকঘর:", "উপজেলা:", "জেলা:"]
_VOCAB = set(DISTRICTS) | set(ADDRESS_WORDS)
_LATIN_LABELS = {"name": r"Name", "date_of_birth": r"Date\s*of\s*Birth", "nid": r"ID\s*NO"}
_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
_SIG_SOURCE = "signature_marks"


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _key(s: str) -> str:
    """Letters, marks and digits only, case folded: how two readings of printed text are compared."""
    return "".join(ch for ch in _nfc(s).casefold() if unicodedata.category(ch)[0] in "LMN")


def _bengali_share(s: str) -> float:
    letters = [c for c in s if c.isalpha() or unicodedata.category(c) == "Mn"]
    return sum("ঀ" <= c <= "৿" for c in letters) / len(letters) if letters else 0.0


def card_side(page: Page, fields: list[ExtractedField]) -> Optional[str]:
    """"front", "back" or None for a page that is not an NID card."""
    if is_nid(page, fields):  # and more than a form that asks for an NID number
        keys = {f.key for f in fields if f.page_index == page.index and f.key} & set(NID_ORDER)
        head = _key(" ".join(r.text for r in page.regions if r.text))
        marked = any(_key(m) in head for m in ("জাতীয় পরিচয়", "national id card", "গণপ্রজাতন্ত্রী"))
        if len(keys) >= 4 or (marked and len(keys) >= 3):
            return "front"
    text = " ".join(_nfc(r.text) for r in page.regions if r.text)
    marks = 0
    for probe in ("এই কার্ডটি", "সম্পত্তি", "নিকটস্থ পোস্ট অফিসে", "অনুরোধ করা হলো", "প্রদানকারী কর্তৃপক্ষের",
                  "প্রদানের তারিখ", "ঠিকানা"):
        k = _key(probe)
        best = max((SequenceMatcher(None, k, _key(r.text)[i:i + len(k)], autojunk=False).ratio()
                    for r in page.regions if r.text for i in range(0, max(1, len(_key(r.text)) - len(k) + 1))),
                   default=0.0)
        marks += best >= 0.75
    return "back" if marks >= 3 and "Date of Birth" not in text else None


def match_printed(text: str, phrases: list[str], min_ratio: float = 0.62) -> Optional[tuple[str, float]]:
    """(the run of printed words this line most likely is, similarity) or None."""
    best: tuple[float, Optional[str]] = (0.0, None)
    for ph in phrases:
        # Latin letters in a Bengali line are the English model reading Bengali print: leave them out
        k = _key(re.sub(r"[A-Za-z]", "", text) if _bengali_share(ph) > 0.8 else text)
        if len(k) < 6:
            continue
        words = ph.split()
        for i in range(len(words)):
            for j in range(i + 1, len(words) + 1):
                cand = " ".join(words[i:j])
                ck = _key(cand)
                if len(ck) > len(k) * 1.5 + 4:
                    break
                if abs(len(ck) - len(k)) > max(4, 0.35 * len(k)):
                    continue
                r = SequenceMatcher(None, k, ck, autojunk=False).ratio()
                if r > best[0]:
                    best = (r, cand)
    return (best[1], best[0]) if best[1] and best[0] >= min_ratio else None


def _suggest(r: Region, value: str, source: str, reason: str) -> None:
    if r.human_verified or not value or " ".join(value.split()) == " ".join((r.text or "").split()):
        return
    r.suggestion = FieldSuggestion(value=value, source=source, reason=reason)


# ---- issue date ("প্রদানের তারিখ: ২২/০৩/২০০৮") ----

_TAIL = re.compile(r"([0-9০-৯][0-9০-৯/\-.\s]{5,}[0-9০-৯])\s*$")


def read_issue_date(text: str) -> Optional[tuple[str, str]]:
    """(dd/mm/yyyy, why) from a date whose separators were lost or read as a digit ("২২০০৩ ২০০৮")."""
    m = _TAIL.search(to_ascii_digits(text))
    if not m:
        return None
    raw = m.group(1)
    parts = re.findall(r"\d+", raw)
    whole = re.match(r"^(\d{1,2})\D+(\d{1,2})\D+(\d{4})$", raw.strip())
    if whole:
        d, mo, y = map(int, whole.groups())
        why = "Read as printed."
    else:
        digits = "".join(parts)
        yi = None
        for i in range(len(digits) - 4, -1, -1):  # the year is the last 19xx/20xx
            if digits[i:i + 2] in ("19", "20"):
                yi = i
                break
        if yi is None:
            return None
        y, rest = int(digits[yi:yi + 4]), digits[:yi]
        if len(rest) == 4:
            d, mo = int(rest[:2]), int(rest[2:])
            why = "The slashes between day, month and year were not read."
        elif len(rest) == 5 and rest[2] in "01179":
            d, mo = int(rest[:2]), int(rest[3:])
            why = f'A slash was read as "{rest[2]}" and another was not read.'
        elif len(rest) == 6 and rest[2] in "0179" and rest[5] in "0179":
            d, mo = int(rest[:2]), int(rest[3:5])
            why = "The slashes were read as digits."
        else:
            return None
    try:
        when = date(y, mo, d)
    except ValueError:
        return None
    if not (1990 <= when.year <= date.today().year):
        return None
    return f"{when.day:02d}/{when.month:02d}/{when.year}", why


# ---- address ----

def _fix_word(w: str) -> Optional[str]:
    """Spelling for an address word one or two letters off a district, address word or name word."""
    core = w.strip(",;:।.-_'\"`")
    if len(core) < 3 or _bengali_share(core) < 1.0 or core in _VOCAB or core in NAME_WORDS:
        return None
    allowed = 1 if len(core) <= 5 else 2
    scored = sorted((distance(core, c), c) for c in _VOCAB if abs(len(c) - len(core)) <= 2)
    if scored and scored[0][0] <= allowed and (len(scored) == 1 or scored[1][0] > scored[0][0]):
        return w.replace(core, scored[0][1])
    n = nearest_name_word(core)
    return w.replace(core, n) if n else None


def _split_word(w: str) -> Optional[list[str]]:
    """Address words read as one ("সদরসিলেটসিটি" -> সদর সিলেট সিটি), when every part is a known word
    with at most one changed letter in total."""
    core = w.strip(",;:।.-_")
    if len(core) < 6 or core in _VOCAB:
        return None
    pool = _VOCAB | {x for x in NAME_WORDS if len(x) >= 3}

    def best(s: str, budget: int) -> Optional[list[str]]:
        if not s:
            return []
        for i in range(len(s), 1, -1):
            head = s[:i]
            if head in pool:
                tail = best(s[i:], budget)
                if tail is not None:
                    return [head] + tail
            elif budget and len(head) >= 4:
                near = [c for c in _VOCAB if abs(len(c) - len(head)) <= 1 and distance(head, c) <= 1]
                if len(near) == 1:
                    tail = best(s[i:], 0)
                    if tail is not None:
                        return [near[0]] + tail
        return None

    parts = best(core, 1)
    return parts if parts and len(parts) > 1 else None


def _fix_labels(text: str) -> str:
    for lab in ADDRESS_LABELS:
        k = _key(lab)
        words = text.split()
        for n in (2, 1):
            for i in range(len(words) - n + 1):
                chunk = " ".join(words[i:i + n])
                ck = _key(chunk)
                if ck == k and chunk == lab:
                    break
                if ck and abs(len(ck) - len(k)) <= 2 and distance(ck, k) <= (1 if len(k) <= 4 else 2):
                    words[i:i + n] = [lab]
                    text = " ".join(words)
                    break
            else:
                continue
            break
    return re.sub(r"([:;,])(?=\S)", r"\1 ", text)


def tidy_address_line(text: str) -> tuple[str, list[str]]:
    """(suggested line, what changed)."""
    changed: list[str] = []
    t = _nfc(text).replace("_", ", ")
    words = t.split()
    if words and _bengali_share(t) >= 0.8 and re.fullmatch(r"[A-Za-z@'`]{1,4}[;:,.]?", words[0]):
        changed.append(f'removed "{words[0]}" (not Bengali; a misread mark)')
        words = words[1:]
    t = _fix_labels(" ".join(words))
    out = []
    for w in t.split():
        if w in ADDRESS_LABELS:
            out.append(w)
            continue
        parts = _split_word(w)
        if parts:
            changed.append(f'"{w.strip(",;:")}" → "{" ".join(parts)}"')
            out.append(w.replace(w.strip(",;:।.-_"), " ".join(parts)))
            continue
        f = _fix_word(w)
        if f and f != w:
            changed.append(f'"{w.strip(",;:")}" → "{f.strip(",;:")}"')
            out.append(f)
        else:
            out.append(w)
    t = " ".join(out)
    labels_before = sum(lab in _nfc(text) for lab in ADDRESS_LABELS)
    if sum(lab in t for lab in ADDRESS_LABELS) > labels_before:
        changed.insert(0, "address label spelled as printed on the card")
    return t, changed


def _known_share(text: str) -> float:
    ws = [w.strip(",;:।.-") for w in text.split()]
    ws = [w for w in ws if w]
    if not ws:
        return 0.0
    good = sum(1 for w in ws if w in _VOCAB or w in NAME_WORDS or re.fullmatch(r"[০-৯0-9]+(য়|য়|র্থ|ম|ষ্ঠ)?", w)
               or w in ADDRESS_LABELS)
    return good / len(ws)


def _address_start(regs: list[Region]) -> Optional[Region]:
    for r in regs:
        head = _key(r.text)[:6]
        if head and SequenceMatcher(None, head, _key("ঠিকানা"), autojunk=False).ratio() >= 0.66:
            return r
    return None


def _cy(r: Region) -> float:
    return (r.bbox.y0 + r.bbox.y1) / 2 if r.bbox else 0.0


# ---- front ----

def _strip_marks(text: str) -> Optional[tuple[str, str]]:
    """(line from its label on, marks before the label) when a front line has marks before a Latin label."""
    for pat in _LATIN_LABELS.values():
        m = re.search(r"(?i)\b" + pat, text)
        if m and m.start() > 0:
            head = text[:m.start()].strip()
            if head and len(_key(head)) <= 8 and not re.search(r"[A-Za-z]{3,}", head):
                return text[m.start():], head
    return None


def _front(page: Page, fields: list[ExtractedField]) -> None:
    used = {i for f in fields if f.page_index == page.index for i in (f.label_region_id, f.value_region_id) if i}
    for r in page.regions:
        if not r.text or r.human_verified:
            continue
        cut = _strip_marks(r.text)
        if cut:
            clean, marks = cut
            _suggest(r, clean, _SIG_SOURCE, f'"{marks}" before the label is not printed text (the holder\'s '
                                            "signature is printed beside this line). Remove it?")
            seen, keep = {_key(clean)}, []
            for c in r.candidates:  # other readings: the same marks read in other ways are not useful
                cc = _strip_marks(c.text)
                txt = cc[0] if cc else c.text
                if _key(txt) in seen or not re.search(r"[A-Za-z0-9০-৯]", txt):
                    continue
                seen.add(_key(txt))
                keep.append(TextCandidate(text=txt, confidence=c.confidence, provider_id=c.provider_id,
                                          variant_id=c.variant_id))
            r.candidates = keep
            continue
        if r.id in used:
            continue
        hit = match_printed(r.text, FRONT_TEXT)
        if hit and _key(hit[0]) != _key(r.text):
            _suggest(r, hit[0], "nid_printed_text",
                     f"This is the text printed on every NID card ({round(hit[1] * 100)}% alike).")


# ---- back ----

def _back(page: Page, fields: list[ExtractedField]) -> list[ExtractedField]:
    regs = sorted([r for r in page.regions if r.text and r.bbox is not None
                   and r.type not in (RegionType.IMAGE, RegionType.CHECKBOX, RegionType.TABLE)], key=_cy)
    issuer_y, issue = None, None
    for r in regs:
        if re.search(r"প্রদানের|তারিখ|তারিব", r.text) and _TAIL.search(r.text):
            issuer_y = issuer_y or r.bbox.y0
            issue = issue or r
        elif match_printed(r.text, [BACK_ISSUER], 0.7):
            issuer_y = issuer_y or r.bbox.y0
    # printed lines (notice, issuer line)
    for r in regs:
        if r.human_verified:
            continue
        tail = _TAIL.search(r.text) if r is issue else None
        head = r.text[:tail.start()] if tail else r.text
        hit = match_printed(head, BACK_TEXT)
        if not hit:
            continue
        text = hit[0]
        reason = f"This is the text printed on the back of every NID card ({round(hit[1] * 100)}% alike)."
        if tail:
            d = read_issue_date(r.text)
            text += " " + (d[0].translate(_BN_DIGITS) if d else tail.group(1).strip())
            if d:
                reason += f" Date: {d[1]} Check it on the card."
        if _key(text) != _key(r.text):
            _suggest(r, text, "nid_printed_text", reason)
    # address: from the line that starts with ঠিকানা down to the issuer line
    start = _address_start(regs)
    if start is not None:  # the notice above the address is printed in two lines on every card
        above = [r for r in regs if r.bbox.y1 <= start.bbox.y0 + 0.01]
        rows: list[list[Region]] = []
        for r in above:
            if rows and abs(_cy(rows[-1][0]) - _cy(r)) < 0.025:
                rows[-1].append(r)
            else:
                rows.append([r])
        if len(rows) == 2 and all(len(row) == 1 for row in rows):
            for row, printed in zip(rows, BACK_NOTICE_LINES):
                r = row[0]
                bn = _key(re.sub(r"[A-Za-z]", "", r.text))
                sm = SequenceMatcher(None, bn, _key(printed), autojunk=False)
                alike = sum(b.size for b in sm.get_matching_blocks()) / len(bn) if len(bn) >= 4 else 0.0
                if not r.human_verified and alike >= 0.6 and _key(printed) != _key(r.text):
                    r.suggestion = FieldSuggestion(
                        value=printed, source="nid_printed_text",
                        reason=f"The back of every NID card prints this notice in two lines; this is line "
                               f"{BACK_NOTICE_LINES.index(printed) + 1} ({round(alike * 100)}% of what was read fits it).")
    out: list[ExtractedField] = []
    if start is not None:
        bottom = issuer_y if issuer_y is not None else 1.0
        block = [r for r in regs if r.bbox.y0 >= start.bbox.y0 - 0.02 and r.bbox.y1 <= bottom + 0.01
                 and r is not issue and not match_printed(r.text, BACK_TEXT, 0.7)]
        block.sort(key=lambda r: (round(_cy(r), 2), r.bbox.x0))
        pieces = []
        for r in block:
            text = r.text
            base = text
            mine = _known_share(tidy_address_line(text)[0])
            for c in r.candidates:  # another reading, only when clearly more of it is known words
                if c.text and _known_share(tidy_address_line(c.text)[0]) > mine + 0.15:
                    base, mine = c.text, _known_share(tidy_address_line(c.text)[0])
            if r is start or r.bbox.x0 < start.bbox.x0 + 0.02:
                text = re.sub(r"^\s*[\[(]?\S*?\s*[:ঃ;]\s*", "", text, count=1) if r is start else text
                base = re.sub(r"^\s*[\[(]?\S*?\s*[:ঃ;]\s*", "", base, count=1) if r is start else base
            if not r.human_verified:
                fixed, changed = tidy_address_line(base)
                if changed and changed[0].startswith("removed") and "ডাকঘর" in fixed and "গ্রাম/রাস্তা" not in fixed \
                        and any("বাসা/হোল্ডিং" in (x.suggestion.value if x.suggestion else x.text) for x in block
                                if x is not r and _cy(x) < _cy(r)):
                    fixed = "গ্রাম/রাস্তা: " + fixed
                    changed[0] += '; the card prints "গ্রাম/রাস্তা:" at the start of this line'
                if fixed and " ".join(fixed.split()) != " ".join(text.split()):
                    full = ("ঠিকানা: " + fixed) if r is start else fixed
                    why = "; ".join(changed) if changed else ""
                    if base != r.text and base not in (text, r.text):
                        why = ("another reading of this line has more known words; " + why).rstrip("; ")
                    _suggest(r, full, "address_words", "Address words as commonly spelled: " + why + "."
                             if why else "Address words as commonly spelled.")
            pieces.append(text.strip())
        value = " ".join(p for p in pieces if p).strip(" ,;")
        if value:
            sug_parts = []
            for r in block:
                s = r.suggestion.value if r.suggestion and r.suggestion.source == "address_words" else r.text
                if r is start:
                    s = re.sub(r"^\s*[\[(]?\S*?\s*[:ঃ;]\s*", "", s, count=1)
                sug_parts.append(s.strip())
            f = ExtractedField(id=f"p{page.index}-nid-address", page_index=page.index, label="ঠিকানা", key="address",
                               value=value, label_region_id=start.id, value_region_id=start.id, bbox=start.bbox,
                               tier=ConfidenceTier.LOW if any(r.tier == ConfidenceTier.LOW for r in block)
                               else ConfidenceTier.MEDIUM)
            f.warnings.append(f"Address from {len(block)} line(s) under ঠিকানা on the back of the NID card. "
                              "Check it before use.")
            out.append(f)
    if issue is not None:
        tail = _TAIL.search(issue.text)
        raw = tail.group(1).strip() if tail else ""
        d = read_issue_date(issue.text)
        f = ExtractedField(id=f"p{page.index}-nid-issue", page_index=page.index, label="প্রদানের তারিখ", key="date",
                           value=raw, label_region_id=issue.id, value_region_id=issue.id, bbox=issue.bbox,
                           tier=issue.tier if issue.tier != ConfidenceTier.UNKNOWN else ConfidenceTier.LOW)
        if d and d[1] != "Read as printed.":
            f.valid = False
            f.suggestion = FieldSuggestion(value=d[0], source="date_check", reason=d[1] + " Check it on the card.")
            f.warnings.append(f'Suggested reading: "{d[0]}". {d[1]}')
        elif d:
            f.value, f.valid = d[0], True
        out.append(f)
    return out


def refine_card(page: Page, fields: list[ExtractedField]) -> tuple[list[ExtractedField], set[str]]:
    """(new fields, ids of fields they replace) for an NID page; region suggestions are set in place."""
    for r in page.regions:
        if r.suggestion and r.suggestion.source in ("nid_printed_text", "address_words", _SIG_SOURCE):
            r.suggestion = None  # computed again below
    side = card_side(page, fields)
    if side == "front":
        _front(page, fields)
        return [], set()
    if side != "back":
        return [], set()
    new = _back(page, fields)
    covered = set()
    addr = next((f for f in new if f.key == "address"), None)
    issue = next((f for f in new if f.id.endswith("-nid-issue")), None)
    block_ids = set()
    if addr is not None:
        block_ids = {r.id for r in page.regions if r.bbox and addr.bbox
                     and addr.bbox.y0 - 0.02 <= r.bbox.y0 <= (issue.bbox.y0 if issue and issue.bbox else 1.0)}
    for f in fields:
        if f.page_index != page.index or f.human_verified:
            continue
        if (addr is not None and (f.key == "address" or f.value_region_id in block_ids)) or \
                (issue is not None and f.value_region_id == issue.value_region_id):
            covered.add(f.id)
    return new, covered


def side_of(result) -> Optional[str]:
    """"front" / "back" for an NID card result (first page), else None."""
    for page in result.pages:
        s = card_side(page, [f for f in result.fields if f.page_index == page.index])
        if s:
            return s
    return None


def bn_digits(s: str) -> str:
    return s.translate(_BN_DIGITS)


__all__ = ["card_side", "match_printed", "read_issue_date", "tidy_address_line", "refine_card", "side_of",
           "FRONT_TEXT", "BACK_TEXT", "DISTRICTS"]
