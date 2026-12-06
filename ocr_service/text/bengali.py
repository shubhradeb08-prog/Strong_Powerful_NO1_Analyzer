"""Tidying Bengali text read by OCR so it can be drawn.

The readers sometimes give letter sequences no Bengali word can have: two vowel signs in a row
("প্রসঙ্গেো"), or a vowel sign or hasanta after a space. Fonts draw those
with a dotted circle, which looks like a broken font. Only such impossible marks are changed here;
real letters are never added.
"""
from __future__ import annotations

import re
import unicodedata

_SIGNS = "া-ৄেৈোৌৗ"  # dependent vowel signs
_MARKS = "ঁ-ঃ়" + _SIGNS + "্"
_LETTER = "অ-হৎড়-য়ৠৡৰৱ"

_JOIN = {"ো": "ো", "ৌ": "ৌ"}  # ে+া = ো, ে+ৗ = ৌ (same letter, two parts)
_TWO_SIGNS = re.compile(f"([{_SIGNS}])([{_SIGNS}])")
_ORPHAN = re.compile(f"(^|[^{_LETTER}{_MARKS}‌‍])([{_MARKS}]+)")
_REPEAT = re.compile(f"([{_MARKS}])\\1+")


def tidy(text: str | None) -> str | None:
    """Text with impossible Bengali marks removed. Text without Bengali is returned as it is."""
    if not text or not re.search("[ঀ-৿]", text):
        return text
    t = unicodedata.normalize("NFC", text)
    for a, b in _JOIN.items():
        t = t.replace(a, b)
    t = _REPEAT.sub(r"\1", t)
    while True:  # two vowel signs on one letter: keep the first, the reader saw it first
        n = _TWO_SIGNS.sub(r"\1", t)
        if n == t:
            break
        t = n
    t = _ORPHAN.sub(r"\1", t)
    return t
