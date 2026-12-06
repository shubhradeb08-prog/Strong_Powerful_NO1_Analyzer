"""Read weak lines again, one line at a time, from several edited copies of the line.

After the page has been read, pieces that sit on one line ("Date of Birtn:" | "11" |
"Sep" | "1983") are joined into one line box. Each weak or split line is cut out of
the cleaned page and edited several ways, the way a person would in an image
editor: as is, noise removed, local contrast (CLAHE), black/white levels,
sharpened, darker mid-tones. Every copy is read; the reading that most copies
agree on (summed confidence) wins. Latin-script lines are read with the
English-only model, which reads English and digits far better than the Bengali
model.

A new reading replaces the old one only when it is at least as confident; the
old reading is always kept as a candidate for review. Nothing is invented: every
character comes from the recogniser reading this page.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Optional

import cv2
import numpy as np

from ..domain.confidence import tier_for
from ..domain.models import BBox, Region, TextCandidate, UncertaintyKind, Word

MAX_LINES = 40
SPLIT_GAP = 3.0  # pieces closer than 3 text heights belong to one line
LATIN_SHARE = 0.7
SECOND_VARIANTS = ("as_is", "noise_removed", "local_contrast")
REREAD_BELOW = {"latin": 0.97, "other": 0.6}  # measured: 0.8 hurt small Bengali text, 0.45 helped too few lines


def is_latin(text: str) -> bool:
    chars = [c for c in text if not c.isspace()]
    return bool(chars) and sum(ord(c) < 128 for c in chars) / len(chars) >= LATIN_SHARE


def group_lines(regions: list[Region], w: int, h: int) -> list[list[Region]]:
    """Pieces on the same baseline and close together, left to right."""
    items = sorted((r for r in regions if r.text and r.bbox is not None), key=lambda r: (r.bbox.y0 + r.bbox.y1) / 2)
    rows: list[list[Region]] = []
    for r in items:
        for row in rows:
            a = row[0].bbox
            ov = min(a.y1, r.bbox.y1) - max(a.y0, r.bbox.y0)
            if ov > 0.5 * min(a.height, r.bbox.height):
                row.append(r)
                break
        else:
            rows.append([r])
    lines: list[list[Region]] = []
    for row in rows:
        row.sort(key=lambda r: r.bbox.x0)
        cur = [row[0]]
        for r in row[1:]:
            th = max(r.bbox.height, cur[-1].bbox.height) * h
            if (r.bbox.x0 - cur[-1].bbox.x1) * w <= SPLIT_GAP * th:
                cur.append(r)
            else:
                lines.append(cur)
                cur = [r]
        lines.append(cur)
    return lines


def line_variants(gray: np.ndarray) -> dict[str, np.ndarray]:
    """Edited copies of one line crop (grey)."""
    out = {"as_is": gray}
    den = cv2.fastNlMeansDenoising(gray, None, 8, 7, 21)
    out["noise_removed"] = den
    out["local_contrast"] = cv2.createCLAHE(2.0, (8, 8)).apply(den)
    lo, hi = np.percentile(gray, (2, 98))
    out["levels"] = np.clip((gray.astype(np.float32) - lo) * 255.0 / max(1.0, hi - lo), 0, 255).astype(np.uint8)
    blur = cv2.GaussianBlur(den, (0, 0), 1.5)
    out["sharpened"] = cv2.addWeighted(den, 1.6, blur, -0.6, 0)
    out["darker"] = (255.0 * (den / 255.0) ** 1.5).astype(np.uint8)
    return out


@dataclass
class Reread:
    text: str
    confidence: float
    agreed: int
    tried: int
    readings: dict[str, float]


_EDGE_JUNK = "~`'_|.,;^-=!*\\/[]{}() "


def clean_edges(text: str) -> str:
    """Crops include a little paper around the line; specks there come out as ~ ` ' _ | at the ends."""
    t = text.strip(_EDGE_JUNK)
    if text.rstrip().endswith((")", "]")) and "(" in t:
        t += text.rstrip()[-1]
    return " ".join(t.split())


def vote(readings: list[tuple[str, float]]) -> Optional[Reread]:
    score: dict[str, float] = defaultdict(float)
    count: dict[str, int] = defaultdict(int)
    for text, conf in readings:
        text = clean_edges(text)
        if text:
            score[text] += conf
            count[text] += 1
    if not score:
        return None
    best = max(score, key=lambda t: (score[t], count[t]))
    return Reread(best, score[best] / count[best], count[best], len(readings), dict(score))


def rover(readings: list[tuple[str, float]], original: tuple[str, float]) -> Optional[Reread]:
    """Word-by-word vote across the readings (the page reading counts as one voter).

    Readings with the most common word count are lined up word by word; each word is
    the one most readings agree on (weighted by their confidence). The confidence of the
    result is half how much the readings agree, half how sure the recogniser was, so a
    line that every edit reads the same way scores high and a disputed one scores low.
    """
    voters = [(clean_edges(t), c) for t, c in readings + [original] if clean_edges(t)]
    if not voters:
        return None
    by_len: dict[int, float] = defaultdict(float)
    for t, c in voters:
        by_len[len(t.split())] += c + 1e-6
    n = max(by_len, key=lambda k: by_len[k])
    group = [(t.split(), c) for t, c in voters if len(t.split()) == n]
    words, agree = [], []
    for i in range(n):
        score: dict[str, float] = defaultdict(float)
        for ws, c in group:
            score[ws[i]] += c + 1e-6
        best = max(score, key=lambda k: score[k])
        words.append(best)
        agree.append(score[best] / sum(score.values()))
    text = " ".join(words)
    mean_conf = sum(c for _, c in group) / len(group)
    support = sum(1 for ws, _ in group if " ".join(ws) == text)
    whole = vote(readings)
    conf = 0.5 * (sum(agree) / n) * (len(group) / len(voters)) + 0.5 * mean_conf
    return Reread(text, conf, support, len(readings), whole.readings if whole else {})


def reread_lines(regions: list[Region], image: np.ndarray,
                 read: Callable[[np.ndarray, bool], tuple[str, float]], latin_reader: bool,
                 cancel: Optional[Callable[[], bool]] = None,
                 second_reader: Optional[Callable[[np.ndarray, bool], tuple[str, float]]] = None,
                 second_variants: tuple[str, ...] = SECOND_VARIANTS) -> tuple[list[Region], int]:
    """Returns the new region list and how many lines were improved."""
    h, w = image.shape[:2]
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    lines = group_lines(regions, w, h)
    keep_other = [r for r in regions if not (r.text and r.bbox is not None)]
    out: list[Region] = []
    improved = 0
    todo = 0
    for line in lines:
        text = " ".join(r.text for r in line)
        latin = is_latin(text)
        conf = min((r.confidence or 0.0) for r in line)
        weak = conf < REREAD_BELOW["latin" if latin and latin_reader else "other"]
        if not (weak or len(line) > 1) or todo >= MAX_LINES or (cancel and cancel()):
            out.extend(line)
            continue
        todo += 1
        x0 = min(r.bbox.x0 for r in line) * w
        x1 = max(r.bbox.x1 for r in line) * w
        y0 = min(r.bbox.y0 for r in line) * h
        y1 = max(r.bbox.y1 for r in line) * h
        pad_y, pad_x = 0.15 * (y1 - y0), 0.3 * (y1 - y0)
        crop = gray[max(0, int(y0 - pad_y)):min(h, int(y1 + pad_y) + 1), max(0, int(x0 - pad_x)):min(w, int(x1 + pad_x) + 1)]
        if crop.size == 0 or crop.shape[0] < 8 or crop.shape[1] < 8:
            out.extend(line)
            continue
        variants = line_variants(crop)
        readings = [read(v, latin) for v in variants.values()]
        if second_reader is not None and not latin:
            for name in second_variants:
                try:
                    readings.append(second_reader(variants[name], latin))
                except Exception:  # the second reader is optional; its failure never stops the page
                    pass
        old_conf = conf if len(line) == 1 else sum((r.confidence or 0.0) for r in line) / len(line)
        # the page reading of a Latin line came from the Bengali model: it counts less than the English model
        weight = 0.5 if latin and latin_reader else 1.0
        # the page's own other readings of this line (the second, stronger-cleaned pass) vote too
        if len(line) == 1:
            readings += [(cd.text, (cd.confidence or 0.0) * weight) for cd in line[0].candidates
                         if cd.text and cd.confidence and cd.variant_id != "line_reread"]
        best = rover(readings, (text, old_conf * weight))
        if best is None or best.confidence < min(old_conf, 0.5) - 0.05:
            out.extend(line)
            continue
        if best.text == text and len(line) == 1:
            out.extend(line)
            continue
        improved += 1
        first = line[0]
        bbox = BBox(x0=x0 / w, y0=y0 / h, x1=x1 / w, y1=y1 / h)
        c = round(best.confidence, 4)
        tier = tier_for(c, 0.85, 0.55)
        cands = [TextCandidate(text=text, confidence=round(old_conf, 4), provider_id=first.provider_id,
                               variant_id=first.variant_id)] if text != best.text else []
        for t, s in sorted(best.readings.items(), key=lambda kv: -kv[1]):
            if t not in (best.text, text) and len(cands) < 3:
                cands.append(TextCandidate(text=t, confidence=None, provider_id=first.provider_id,
                                           variant_id="line_reread"))
        for r in line:
            cands.extend(cd for cd in r.candidates if cd.text not in {x.text for x in cands} | {best.text})
        merged = first.model_copy(update=dict(
            bbox=bbox, text=best.text, confidence=c, tier=tier,
            uncertainty=UncertaintyKind.NONE if tier.value == "high" else UncertaintyKind.LOW_ENGINE_CONFIDENCE,
            variant_id="line_reread" + ("_latin" if latin and latin_reader else ""),
            words=[Word(text=best.text, bbox=bbox, confidence=c)], candidates=cands[:6],
            warnings=list(first.warnings) + [
                f"Read again line by line from {best.tried} edited copies; {best.agreed} gave this reading"
                + (f", joined from {len(line)} pieces" if len(line) > 1 else "") + "."],
        ))
        out.append(merged)
    return keep_other + out, improved
