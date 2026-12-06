"""Amounts in words (English and Bengali, lakh/crore system) and the figures-vs-words check.

Bank forms write an amount twice: in figures ("1,25,000") and in words
("One Lakh Twenty Five Thousand Taka Only" / "এক লক্ষ পঁচিশ হাজার টাকা মাত্র").
`words_to_number` reads the words back to a number so the two can be compared,
and `number_to_words_en/bn` write the words for filling a bank format.
Nothing is guessed: a word that is not a number word (after a small allowance
for OCR slips, which is reported) makes the parse fail.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Optional

_EN_SMALL = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
             "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_EN_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]

# Bengali numbers 0-99 each have their own word.
_BN_1_99 = (
    "এক দুই তিন চার পাঁচ ছয় সাত আট নয় দশ "
    "এগারো বারো তেরো চৌদ্দ পনেরো ষোলো সতেরো আঠারো উনিশ বিশ "
    "একুশ বাইশ তেইশ চব্বিশ পঁচিশ ছাব্বিশ সাতাশ আঠাশ ঊনত্রিশ ত্রিশ "
    "একত্রিশ বত্রিশ তেত্রিশ চৌত্রিশ পঁয়ত্রিশ ছত্রিশ সাঁইত্রিশ আটত্রিশ ঊনচল্লিশ চল্লিশ "
    "একচল্লিশ বিয়াল্লিশ তেতাল্লিশ চুয়াল্লিশ পঁয়তাল্লিশ ছেচল্লিশ সাতচল্লিশ আটচল্লিশ ঊনপঞ্চাশ পঞ্চাশ "
    "একান্ন বায়ান্ন তিপ্পান্ন চুয়ান্ন পঞ্চান্ন ছাপ্পান্ন সাতান্ন আটান্ন ঊনষাট ষাট "
    "একষট্টি বাষট্টি তেষট্টি চৌষট্টি পঁয়ষট্টি ছেষট্টি সাতষট্টি আটষট্টি ঊনসত্তর সত্তর "
    "একাত্তর বাহাত্তর তিয়াত্তর চুয়াত্তর পঁচাত্তর ছিয়াত্তর সাতাত্তর আটাত্তর ঊনআশি আশি "
    "একাশি বিরাশি তিরাশি চুরাশি পঁচাশি ছিয়াশি সাতাশি অষ্টাশি ঊননব্বই নব্বই "
    "একানব্বই বিরানব্বই তিরানব্বই চুরানব্বই পঁচানব্বই ছিয়ানব্বই সাতানব্বই আটানব্বই নিরানব্বই"
).split()
assert len(_BN_1_99) == 99

_SCALES = {  # word -> multiplier; "hundred" multiplies the running group
    "hundred": 100, "thousand": 1_000, "lakh": 100_000, "lac": 100_000, "lakhs": 100_000, "lacs": 100_000,
    "crore": 10_000_000, "crores": 10_000_000, "million": 1_000_000, "billion": 1_000_000_000,
    "শত": 100, "শো": 100, "হাজার": 1_000, "লক্ষ": 100_000, "লাখ": 100_000, "কোটি": 10_000_000,
}
_SKIP = {"and", "taka", "tk", "tk.", "bdt", "only", "in", "words", "word", "the", "sum", "of", "amount", "rupees",
         "টাকা", "মাত্র", "কথায়", "শুধু", "এবং", "ও"}
_PAISA = {"paisa", "poisa", "poisha", "paise", "পয়সা"}


def _norm(word: str) -> str:
    w = unicodedata.normalize("NFC", word).casefold().strip(".,;:()[]/-–—'\"")
    return w.replace("ঊ", "উ")  # ঊনত্রিশ / উনত্রিশ are both written


_VOCAB: dict[str, int] = {}
for i, w in enumerate(_EN_SMALL):
    _VOCAB[w] = i
for i, w in enumerate(_EN_TENS):
    if w:
        _VOCAB[w] = i * 10
_VOCAB["fourty"] = 40  # common misspelling on forms
for i, w in enumerate(_BN_1_99, start=1):
    _VOCAB[_norm(w)] = i
for alias, v in {"দুয়ে": 2, "ছ": 6, "এগার": 11, "বার": 12, "তের": 13, "পনের": 15, "ষোল": 16, "সতের": 17, "আঠার": 18,
                 "কুড়ি": 20, "শূন্য": 0}.items():
    _VOCAB[_norm(alias)] = v
_ALL_WORDS = list(_VOCAB) + list(_SCALES) + list(_SKIP) + list(_PAISA)


@dataclass
class WordsParse:
    value: Optional[Decimal]
    read_as: list[tuple[str, str]] = field(default_factory=list)  # (as written, understood as) for OCR slips
    problem: Optional[str] = None


def _lookup(tok: str, read_as: list) -> Optional[str]:
    n = _norm(tok)
    if not n:
        return ""
    if n in _VOCAB or n in _SCALES or n in _SKIP or n in _PAISA:
        return n
    if len(n) >= 4:  # tolerate one OCR slip in longer words ("Thousnad", "লক্ষ্য")
        m = difflib.get_close_matches(n, _ALL_WORDS, n=1, cutoff=0.8)
        if m:
            read_as.append((tok, m[0]))
            return m[0]
    return None


def _split_tokens(text: str) -> list[str]:
    t = unicodedata.normalize("NFC", text)
    t = re.sub(r"[-–—]", " ", t)
    out = []
    for x in re.split(r"[\s,;:()\[\]/]+", t):
        # "একশত" / "পাঁচশো" are often written as one word
        m = re.fullmatch(r"(.+?)(শত|শো)", x)
        if m and _norm(m.group(1)) in _VOCAB:
            out += [m.group(1), m.group(2)]
        elif x:
            out.append(x)
    return out


def _group_value(tokens: list[str], read_as: list) -> tuple[Optional[int], Optional[str]]:
    total = 0
    current = 0
    seen = False
    for tok in tokens:
        n = _lookup(tok, read_as)
        if n is None:
            return None, f'"{tok}" is not a number word'
        if n == "" or n in _SKIP:
            continue
        if n in _VOCAB:
            current += _VOCAB[n]
            seen = True
        elif n in _SCALES:
            mult = _SCALES[n]
            seen = True
            if mult == 100:
                current = (current or 1) * 100
            else:
                total += (current or 1) * mult
                current = 0
    if not seen:
        return None, "no number words found"
    return total + current, None


def words_to_number(text: str) -> WordsParse:
    """'One Lakh Twenty Five Thousand Taka Only' -> 125000. Paisa after the taka part become decimals."""
    read_as: list[tuple[str, str]] = []
    tokens = _split_tokens(text)
    norm = [_norm(t) for t in tokens]
    paisa_at = next((i for i, n in enumerate(norm) if n in _PAISA), None)
    taka_part, paisa_part = tokens, []
    if paisa_at is not None:
        cut = next((i for i in range(paisa_at - 1, -1, -1) if norm[i] in ("taka", "টাকা", "and", "এবং", "ও")), None)
        if cut is None:
            return WordsParse(None, read_as, "paisa without a taka part")
        taka_part, paisa_part = tokens[:cut], tokens[cut + 1:paisa_at]
    main, problem = _group_value(taka_part, read_as)
    if main is None:
        return WordsParse(None, read_as, problem)
    value = Decimal(main)
    if paisa_part:
        p, problem = _group_value(paisa_part, read_as)
        if p is None or p >= 100:
            return WordsParse(None, read_as, problem or "paisa must be below 100")
        value += Decimal(p) / 100
    return WordsParse(value, read_as)


def _en_below_100(n: int) -> str:
    if n < 20:
        return _EN_SMALL[n].title()
    t, u = divmod(n, 10)
    return _EN_TENS[t].title() + (f" {_EN_SMALL[u].title()}" if u else "")


def _en_below_1000(n: int) -> str:
    h, r = divmod(n, 100)
    parts = []
    if h:
        parts.append(f"{_EN_SMALL[h].title()} Hundred")
    if r:
        parts.append(_en_below_100(r))
    return " ".join(parts)


def _indian_groups(n: int) -> list[tuple[int, str]]:
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, rest = divmod(n, 1_000)
    return [(crore, "crore"), (lakh, "lakh"), (thousand, "thousand"), (rest, "")]


def number_to_words_en(amount: Decimal | int | str, currency: str = "Taka") -> str:
    """125000 -> 'One Lakh Twenty Five Thousand Taka Only' (lakh/crore system used in Bangladesh)."""
    value = Decimal(str(amount)).quantize(Decimal("0.01"))
    whole = int(value)
    paisa = int((value - whole) * 100)
    if whole == 0:
        words = "Zero"
    else:
        parts = []
        for qty, unit in _indian_groups(whole):
            if not qty:
                continue
            if unit == "crore" and qty >= 100:  # very large: crores of crores
                parts.append(number_to_words_en(qty, currency="").replace(" Only", "").strip() + " Crore")
                continue
            words_q = _en_below_1000(qty) if unit == "" else _en_below_100(qty) if qty < 100 else _en_below_1000(qty)
            parts.append(words_q + (f" {unit.title()}" if unit else ""))
        words = " ".join(parts)
    out = f"{words} {currency}".strip()
    if paisa:
        out += f" and {_en_below_100(paisa)} Paisa"
    return out + " Only"


def _bn_below_1000(n: int) -> str:
    h, r = divmod(n, 100)
    parts = []
    if h:
        parts.append(f"{_BN_1_99[h - 1]} শত")
    if r:
        parts.append(_BN_1_99[r - 1])
    return " ".join(parts)


def number_to_words_bn(amount: Decimal | int | str) -> str:
    """125000 -> 'এক লক্ষ পঁচিশ হাজার টাকা মাত্র'."""
    value = Decimal(str(amount)).quantize(Decimal("0.01"))
    whole = int(value)
    paisa = int((value - whole) * 100)
    names = {"crore": "কোটি", "lakh": "লক্ষ", "thousand": "হাজার"}
    if whole == 0:
        words = "শূন্য"
    else:
        parts = []
        for qty, unit in _indian_groups(whole):
            if not qty:
                continue
            if unit == "crore" and qty >= 100:
                parts.append(number_to_words_bn(qty).replace(" টাকা মাত্র", "") + " কোটি")
                continue
            parts.append(_bn_below_1000(qty) + (f" {names[unit]}" if unit else ""))
        words = " ".join(parts)
    out = f"{words} টাকা"
    if paisa:
        out += f" {_BN_1_99[paisa - 1]} পয়সা"
    return out + " মাত্র"


def parse_amount(text: str) -> Optional[Decimal]:
    """Figures, Bengali digits and lakh-style commas: '৳ ১,২৫,০০০/-' -> 125000."""
    from ..forms.fields import parse_number

    n = parse_number(text)
    if n is None:
        return None
    try:
        return Decimal(n)
    except InvalidOperation:
        return None
