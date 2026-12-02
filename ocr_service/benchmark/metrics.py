"""Accuracy metrics. Pure functions, no engine calls."""
from __future__ import annotations

import re
import unicodedata


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "")
    return re.sub(r"\s+", " ", t).strip()


def levenshtein(a: list | str, b: list | str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(reference: str, hypothesis: str) -> float:
    """Character error rate on NFC-normalised, whitespace-collapsed text.
    Bengali is compared by Unicode code points (vowel signs count as characters)."""
    r, h = normalize(reference), normalize(hypothesis)
    if not r:
        return 0.0 if not h else 1.0
    return levenshtein(r, h) / len(r)


def wer(reference: str, hypothesis: str) -> float:
    r, h = normalize(reference).split(), normalize(hypothesis).split()
    if not r:
        return 0.0 if not h else 1.0
    return levenshtein(r, h) / len(r)


def order_score(reference_lines: list[str], hypothesis_lines: list[str]) -> float:
    """Share of reference line pairs that appear in the same relative order in the output
    (lines matched by exact normalised text; unmatched lines are ignored)."""
    pos = {}
    for i, line in enumerate(hypothesis_lines):
        pos.setdefault(normalize(line), i)
    idx = [pos[normalize(l)] for l in reference_lines if normalize(l) in pos]
    if len(idx) < 2:
        return float("nan")
    pairs = ok = 0
    for i in range(len(idx)):
        for j in range(i + 1, len(idx)):
            pairs += 1
            ok += idx[i] < idx[j]
    return ok / pairs
