"""NID-aware reading: use what is known about a Bangladeshi National ID card to find
fields the general reader missed and to suggest likely spellings of names.

1. Layout. The card always lists নাম, Name, পিতা, মাতা, Date of Birth and ID NO from top to
   bottom. When one of the name lines was not recognised (its label was misread, for example
   "মাতা" as "মতাঃব"), the unused line in its place is taken as that field, and the person is told so.
2. Spelling. A name word that is one or two letters away from a common name word, a reading of the
   same line by another edited copy, or the English name printed on the same card can point to a
   likelier spelling. This is offered as a suggestion; the text read from the page is never changed
   unless the person accepts it.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from ..domain.models import ConfidenceTier, ExtractedField, FieldSuggestion, Page, Region, RegionType
from .bn_names import EN_TO_BN, EN_WORDS, NAME_WORDS
from .fields import KNOWN_LABELS

NID_ORDER = ["name_bn", "name", "father", "mother", "date_of_birth", "nid"]
NAME_KEYS = {"name_bn", "name", "father", "mother", "spouse", "guarantor"}
_NID_MARKS = ["জাতীয় পরিচয়", "জাতীয়", "পরিচয় পত্র", "national id", "id card", "id no", "নির্বাচন কমিশন"]
_PUNCT = ":：;.,'`~-_|"  # not ঃ: it is part of মোঃ


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _is_latin(s: str) -> bool:
    letters = [c for c in s if c.isalpha()]
    return bool(letters) and sum(ord(c) < 128 for c in letters) / len(letters) >= 0.7


# Bengali letters seen confused with each other on real worn NID cards (bold card font, photocopies):
# জ read as গ or ত, ফ as শ, র as ব, ম as য, ন as ল, ল as প, ূ as ৃ. Such a swap counts as half a change.
_CONFUSED = {frozenset(p) for p in [("জ", "গ"), ("জ", "ত"), ("ফ", "শ"), ("র", "ব"), ("ম", "য"), ("ন", "ল"),
                                    ("ল", "প"), ("ূ", "ৃ")]}


def _sub(ca: str, cb: str) -> float:
    if ca == cb:
        return 0.0
    return 0.5 if frozenset((ca, cb)) in _CONFUSED else 1.0


def distance(a: str, b: str) -> float:
    """Edit distance between two words (letters and signs count separately; a commonly confused
    Bengali letter pair counts half)."""
    a, b = _nfc(a), _nfc(b)
    prev = [float(x) for x in range(len(b) + 1)]
    for i, ca in enumerate(a, 1):
        cur = [float(i)]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + _sub(ca, cb)))
        prev = cur
    return prev[-1]


def _allowed(word: str) -> int:
    return 1 if len(word) <= 4 else 2


def _known(word: str) -> bool:
    w = _nfc(word)
    return w in NAME_WORDS or w.casefold().rstrip(".") in EN_WORDS


def nearest_name_word(word: str) -> Optional[str]:
    """The one common name word within one or two letters of `word`, or None (also when two are equally near)."""
    w = _nfc(word)
    latin = _is_latin(w)
    pool = EN_WORDS if latin else NAME_WORDS.keys()
    key = w.casefold() if latin else w
    if not latin:
        key = re.sub(r"[:：]$", "ঃ", key)  # "মো:" is মোঃ with the sign read as a colon
        if key in NAME_WORDS:
            return key if key != w else None
    scored = sorted((distance(key, c), c) for c in pool if abs(len(c) - len(key)) <= 2)
    if not scored:
        return None
    best_d, best = scored[0]
    if best_d == 0 or best_d > _allowed(key):
        return None
    def same_name(a: str, b: str) -> bool:  # two spellings of one name (আহমদ / আহমেদ, ahmad / ahmed)
        if latin:
            return bool(set(EN_TO_BN.get(a, [])) & set(EN_TO_BN.get(b, [])))
        return bool(set(NAME_WORDS.get(a, [])) & set(NAME_WORDS.get(b, [])))

    if any(d == best_d and c != best and not same_name(c, best) for d, c in scored[1:4]):
        return None  # a different name is just as close: do not pick one
    return _case(best, w, latin)


def _resolve(part: str) -> Optional[tuple[str, float]]:
    """(common name word, letters changed) for one part of a word, or None."""
    if len(part) < 2:
        return None
    if _known(part):
        return part, 0
    n = nearest_name_word(part)
    if n is None:
        return None
    latin = _is_latin(part)
    return n, distance(part.casefold() if latin else part, n.casefold() if latin else n)


def split_joined(word: str) -> Optional[list[str]]:
    """Two name words read as one ("KARIMHASAM" -> KARIM HASAN), when exactly one split works
    with at most one changed letter (two for long words)."""
    w = _nfc(word).strip(_PUNCT)
    if len(w) < 5 or _known(w):
        return None
    limit = (1 if len(w) <= 10 else 2) if _is_latin(w) else (1 if len(w) < 8 else 2)
    found: dict[tuple[str, str], float] = {}
    for i in range(2, len(w) - 1):
        a, b = _resolve(w[:i]), _resolve(w[i:])
        if a and b and a[1] + b[1] <= limit:
            key = (a[0], b[0])
            found[key] = min(found.get(key, 99), a[1] + b[1])
    if not found:
        return None
    best = min(found.values())
    picks = [k for k, d in found.items() if d == best]
    if len(picks) != 1:
        return None
    return list(picks[0])


def _case(word: str, like: str, latin: bool) -> str:
    if latin:
        return word.upper() if like.isupper() else word.title()
    return word


def other_names(word: str, chosen: str) -> list[str]:
    """Different names only one letter further away than the chosen one, to show next to a suggestion."""
    w = _nfc(word)
    latin = _is_latin(w)
    key = w.casefold() if latin else re.sub(r"[:：]$", "ঃ", w)
    pool = EN_WORDS if latin else NAME_WORDS
    c0 = chosen.casefold() if latin else chosen
    d0 = distance(key, c0)
    near = sorted((distance(key, c), c) for c in pool if c != c0 and abs(len(c) - len(key)) <= 2)
    out = []
    for d, c in near:
        if d > d0 + 1:
            break
        names = EN_TO_BN.get(c, []) if latin else NAME_WORDS.get(c, [])
        mine = EN_TO_BN.get(c0, []) if latin else NAME_WORDS.get(c0, [])
        if not set(names) & set(mine):
            out.append(_case(c, w, latin))
    return out[:2]


def _words(value: str) -> list[str]:
    return [w for w in value.split() if w.strip(_PUNCT)]


def _from_english(bn_value: str, en_value: str) -> Optional[str]:
    """Bengali spelling of the English name on the card, word by word, choosing the spelling nearest
    to what was read. Only when every word is a known name and the word counts match."""
    bn = _words(bn_value)
    en = [w.strip(_PUNCT).casefold() for w in _words(en_value)]
    if not bn or len(bn) != len(en):
        return None
    out = []
    for read, e in zip(bn, en):
        options = EN_TO_BN.get(e)
        if not options:
            return None
        core = read.strip(_PUNCT)
        if _known(core) and core not in options and distance(core, min(options, key=lambda o: distance(core, o))) > 2:
            return None  # the Bengali line clearly says another real name word: keep what is printed
        out.append(min(options, key=lambda o: distance(core, o)))
    return " ".join(out)


def _strip_label(text: str, key: str) -> tuple[str, Optional[str]]:
    """(value, label as read) when the line starts with something like the field's label."""
    if ":" in text or "：" in text:
        head, _, rest = text.partition(":") if ":" in text else text.partition("：")
        if _label_like(head, key):
            return rest.strip(), head.strip()
    words = text.split()
    if len(words) > 1 and _label_like(words[0], key):
        return " ".join(words[1:]), words[0]
    return text.strip(), None


def _label_like(word: str, key: str) -> bool:
    w = re.sub(r"[ঃ:：;.]", "", _nfc(word)).strip(_PUNCT + " ").casefold()
    if not w:
        return False
    if not w:
        return False
    w = w.replace(" ", "")
    for alias in KNOWN_LABELS.get(key, []):
        a = _nfc(alias).casefold().replace(" ", "")  # "Dateof Birth", "DateofBirth"
        if distance(w, a) <= (1 if len(a) <= 3 else 2):
            return True
    return False


def suggest_name(f: ExtractedField, english_name: Optional[str], other_readings: list[str]) -> Optional[FieldSuggestion]:
    value = f.value or ""
    words = _words(value)
    if not words:
        return None
    latin = _is_latin(value)
    if not latin and english_name and f.key == "name_bn":
        s = _from_english(value, english_name)
        if s and s != " ".join(words):
            return FieldSuggestion(value=s, source="english_name",
                                   reason=f'Matches the English name "{english_name}" printed on the same card.')
    unknown = [w for w in words if not _known(w.strip(_PUNCT))]
    if not unknown:
        return None
    if latin and len(words) == 1:
        parts = split_joined(words[0])
        if parts:
            fixed = [_case(p, words[0], True) for p in parts]
            return FieldSuggestion(value=" ".join(fixed), source="name_list",
                                   reason=f'"{words[0]}" looks like two name words read as one: '
                                          + " + ".join(f'"{p}"' for p in fixed) + ".")
    for r in other_readings:
        rv, _ = _strip_label(r, f.key or "")
        rw = _words(rv)
        if rw and rv != value and all(_known(w.strip(_PUNCT)) for w in rw) and _is_latin(rv) == latin \
                and abs(len(rw) - len(words)) <= 1:
            return FieldSuggestion(value=" ".join(rw), source="other_reading",
                                   reason="Another edited copy of this line read it this way, and every word is a "
                                          "common name.")
    others = [_words(_strip_label(r, f.key or "")[0]) for r in other_readings]
    fixed, changed = [], []
    for i, w in enumerate(words):
        core = w.strip(_PUNCT)
        n = None if _known(core) else nearest_name_word(core)
        if n is None and not _known(core):
            # another reading of the same line has a common name word in this place
            seen = {ow[i].strip(_PUNCT) for ow in others if len(ow) == len(words) and _known(ow[i].strip(_PUNCT))}
            if len(seen) == 1:
                n = seen.pop()
                changed.append(f'"{core}" → "{n}" (another reading of this line)')
                fixed.append(w.replace(core, n))
                continue
        if n is None and not _known(core):
            parts = split_joined(core)
            if parts:
                changed.append(f'"{core}" → "{" ".join(parts)}" (two words read as one)')
                fixed.append(w.replace(core, " ".join(parts)))
                continue
        if n:
            alt = other_names(core, n)
            changed.append(f'"{core}" → "{n}"' + (" (or " + ", ".join(f'"{a}"' for a in alt) + ")" if alt else ""))
        fixed.append(w.replace(core, n) if n else w)
    if changed:
        return FieldSuggestion(value=" ".join(fixed), source="name_list",
                               reason="Close to common name spelling: " + ", ".join(changed) + ".")
    return None


def is_nid(page: Page, fields: list[ExtractedField]) -> bool:
    text = _nfc(" ".join(r.text for r in page.regions if r.text)).casefold()
    keys = {f.key for f in fields if f.page_index == page.index and f.key}
    marked = any(m in text for m in _NID_MARKS)
    return (marked and len(keys & set(NID_ORDER)) >= 2) or len(keys & set(NID_ORDER)) >= 4


def _cy(r) -> float:
    return (r.bbox.y0 + r.bbox.y1) / 2


def find_by_layout(page: Page, fields: list[ExtractedField]) -> list[ExtractedField]:
    """Name fields missing on an NID card, taken from the unused line where the card prints them."""
    mine = [f for f in fields if f.page_index == page.index]
    by_key = {f.key: f for f in mine if f.key in NID_ORDER and f.bbox is not None}
    used = {i for f in mine for i in (f.label_region_id, f.value_region_id) if i}
    lines = [r for r in page.regions if r.text and r.bbox is not None and r.id not in used
             and r.type not in (RegionType.CHECKBOX, RegionType.TABLE, RegionType.IMAGE) and len(r.text.strip()) > 1]
    xs = sorted(f.bbox.x0 for f in by_key.values())
    x_ref = xs[len(xs) // 2] if xs else None
    out = []
    for k in ("name_bn", "name", "father", "mother"):
        if k in by_key:
            continue
        i = NID_ORDER.index(k)
        prev = next((by_key[p] for p in reversed(NID_ORDER[:i]) if p in by_key), None)
        nxt = next((by_key[n] for n in NID_ORDER[i + 1:] if n in by_key), None)
        if prev is None or nxt is None:
            continue  # only fill a gap between two fields that were found
        top, bottom = prev.bbox.y1, nxt.bbox.y0
        cands = [r for r in lines if top - 0.005 <= _cy(r) <= bottom + 0.005
                 and (x_ref is None or abs(r.bbox.x0 - x_ref) < 0.12)]
        latin_wanted = k == "name"
        cands = [r for r in cands if _is_latin(r.text) == latin_wanted]
        if len(cands) != 1:
            continue  # nothing or more than one line in the gap: do not guess
        r = cands[0]
        value, read_as = _strip_label(r.text, k)
        if not _words(value):
            continue
        label = KNOWN_LABELS[k][0]
        f = ExtractedField(id=f"p{page.index}-nid-{k}", page_index=page.index, label=label, key=k, value=value,
                           label_region_id=r.id, value_region_id=r.id, bbox=r.bbox,
                           tier=ConfidenceTier.LOW if r.tier != ConfidenceTier.HIGH else ConfidenceTier.MEDIUM)
        where = f"the line between {prev.label} and {nxt.label}"
        f.warnings.append(f"Found by the NID card layout ({where})"
                          + (f'; the label was read as "{read_as}".' if read_as else "; no label was read.")
                          + " Check it before use.")
        out.append(f)
        lines.remove(r)
    return out


def refine(page: Page, fields: list[ExtractedField]) -> list[ExtractedField]:
    """Adds NID fields found by layout and spelling suggestions for name fields. Returns new fields."""
    regions = {r.id: r for r in page.regions}
    new: list[ExtractedField] = []
    if is_nid(page, fields):
        new = find_by_layout(page, fields)
    mine = [f for f in fields + new if f.page_index == page.index]
    english = None
    for f in sorted(mine, key=lambda f: f.key != "name"):  # the English name first: it helps the Bengali one
        r: Optional[Region] = regions.get(f.value_region_id or "")
        readings = [c.text for c in (r.candidates if r else []) if c.text]
        if f.human_verified or not f.value:
            if f.key == "name" and f.value:
                english = f.value
            continue
        if f.key in ("date_of_birth", "date") and f.valid is False:
            s = suggest_date(f.value, readings)
            if s:
                f.suggestion = s
                f.warnings.append(f'Suggested reading: "{s.value}". {s.reason}')
            continue
        if f.key in ("nid", "mobile", "account_no") and r is not None:
            s = suggest_number(f.value, r.confidence or 0.0, r.candidates, f.key)
            if s:
                f.suggestion = s
                f.warnings.append(f'Suggested reading: "{s.value}". {s.reason}')
            continue
        if f.key not in NAME_KEYS:
            continue
        s = suggest_name(f, english, readings)
        if s and s.value != f.value:
            f.suggestion = s
            f.warnings.append(f'Suggested spelling: "{s.value}". {s.reason}')
        if f.key == "name":
            english = s.value if s and all(_known(w) for w in _words(s.value)) else f.value
    from .nid_card import refine_card

    card_new, covered = refine_card(page, fields + new)
    if covered:  # replaced by the fields read with the card's layout (the whole address, the issue date)
        fields[:] = [f for f in fields if f.id not in covered]
        new = [f for f in new if f.id not in covered]
    return new + card_new


_MONTH_NAMES = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def suggest_date(value: str, other_readings: list[str]) -> Optional[FieldSuggestion]:
    """A date that does not parse: another reading of the line that does, or a month name one letter off."""
    from .fields import parse_date

    for r in other_readings:
        v, _ = _strip_label(r, "date_of_birth")
        if v and v != value and parse_date(v)[0]:
            return FieldSuggestion(value=v, source="other_reading",
                                   reason="Another reading of this line gives a valid date.")
    m = re.match(r"^(\s*\d{1,2}\s+)([A-Za-z]{3,9})(\.?\s+\d{4}\s*)$", value)
    if m:
        word = m.group(2)
        near = [x for x in _MONTH_NAMES if distance(word[:3].casefold(), x) == 1]
        if len(near) > 1:  # "Jur": Jun or Jul; r and n are often confused in print, r and l are not
            look = {frozenset(p) for p in [("r", "n"), ("n", "m"), ("l", "i"), ("u", "v"), ("c", "e"), ("o", "a"),
                                           ("g", "q"), ("b", "h"), ("t", "f")]}
            near = [x for x in near if any(frozenset((a, b)) in look
                                           for a, b in zip(word[:3].casefold(), x) if a != b)]
        if len(near) == 1:
            fixed = m.group(1) + _case(near[0], word, True).title() + m.group(3)
            if parse_date(fixed)[0]:
                return FieldSuggestion(value=" ".join(fixed.split()), source="date_check",
                                       reason=f'"{word}" is one letter away from the month "{near[0].title()}".')
    return None


def suggest_number(value: str, conf: float, candidates, key: str) -> Optional[FieldSuggestion]:
    """Another reading of the same line gives a different number of the right length, read more confidently."""
    from .fields import to_ascii_digits

    mine = re.sub(r"\D", "", to_ascii_digits(value))
    ok_len = {"nid": (10, 13, 17), "mobile": (11, 13)}.get(key)
    best = None
    for c in candidates:
        if not c.text or c.confidence is None or c.confidence <= conf + 0.1:
            continue
        digits = re.findall(r"\d[\d\s-]{6,}\d", to_ascii_digits(c.text))
        for d in digits:
            n = re.sub(r"\D", "", d)
            close = len(n) == len(mine) and sum(1 for a, b in zip(mine, n) if a != b) <= 2  # a misread digit or two
            if n != mine and close and (ok_len is None or len(n) in ok_len) \
                    and (best is None or c.confidence > best[1]):
                best = (n, c.confidence)
    if best is None:
        return None
    diff = sum(1 for a, b in zip(mine, best[0]) if a != b)
    return FieldSuggestion(value=best[0], source="other_reading",
                           reason=f"Another reading of this line gives {best[0]} with more confidence "
                                  f"({best[1]:.0%} against {conf:.0%}); {diff} digit(s) differ. Check against the card.")