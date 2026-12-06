"""Engine routing: local OCR first, optional cloud second opinion.

Routing rules (recorded on every region):
1. Pages that already have a text layer (text PDFs, DOCX) are not OCR'd.
2. A local provider (EasyOCR) reads every other non-blank page.
3. A cloud provider (Gemini) is called ONLY when the user approved upload for
   this document, and ONLY for regions that meet a fallback condition:
   - "low_confidence": the local result is LOW tier, or
   - "not_recognised": no local text exists for the region.
   It is never called just because it is available, and calls stop at the
   per-document cap or on a rate-limit/auth error.
4. Disagreement between engines keeps the local text, stores both as
   candidates, and flags the region for review. Nothing is silently replaced.
"""
from __future__ import annotations

import os
import re
import threading
import time
import unicodedata
from typing import Callable, Optional

import cv2
import numpy as np

from ..domain.models import (
    ConfidenceTier,
    DocumentResult,
    Issue,
    Page,
    Region,
    RegionSource,
    RegionType,
    Severity,
    StageTiming,
    TextCandidate,
    UncertaintyKind,
    utcnow,
)
from ..preprocessing.line_reread import reread_lines
from ..preprocessing.ocr_passes import PRIMARY, STRONG, is_weak, merge_passes, prepare
from .base import AnalyzeOptions, ProviderError
from .registry import UploadDecision

MIN_OCR_SHORT_SIDE = 1000


class Cancelled(Exception):
    pass


def _cloud_cap() -> int:
    raw = os.environ.get("CLOUD_MAX_REGIONS_PER_DOC", "").strip()
    return int(raw) if raw else 20


def _norm(t: Optional[str]) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", t or "")).strip().casefold()


_BENGALI = re.compile(r"[ঀ-৿]")
_LATIN = re.compile(r"[A-Za-z]")
_CONFUSABLE_MIX = re.compile(r"(?=\w*\d)(?=\w*[OoIlSB])\b[\dOoIlSB]{3,}\b")


def semantically_unusual(text: Optional[str]) -> Optional[str]:
    """Cheap flags for 'engine confident but content looks odd'. Returns a reason or None."""
    if not text:
        return None
    for tok in text.split():
        if _BENGALI.search(tok) and _LATIN.search(tok):
            return "Bengali and Latin letters mixed in one word"
    if _CONFUSABLE_MIX.search(text):
        return "digits mixed with look-alike letters (O/0, I/1, S/5, B/8)"
    if re.search(r"(.)\1{4,}", text):
        return "long repeated character run"
    return None


def _prepare_for_ocr(img: np.ndarray) -> tuple[np.ndarray, str]:
    """Uniform upscale only (keeps normalised coordinates exact)."""
    short = min(img.shape[:2])
    if short >= MIN_OCR_SHORT_SIDE:
        return img, "rendered_original"
    f = min(3.0, MIN_OCR_SHORT_SIDE / max(short, 1))
    return cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC), f"rendered_upscaled_x{f:.2f}"


def _timing(result: DocumentResult, stage: str, engine: str, t0: float, start) -> None:
    result.timings.append(StageTiming(stage=stage, engine=engine, started_at=start,
                                      duration_ms=round((time.perf_counter() - t0) * 1000, 2)))


def run_recognition(result: DocumentResult, page_images: dict[int, np.ndarray], decision: UploadDecision,
                    cancel: threading.Event, auto_enhance: bool = True,
                    save_image: Optional[Callable[[int, str, np.ndarray], Optional[str]]] = None) -> list[int]:
    """Run routing on all pages. Returns indices of pages where recognition failed.

    With auto_enhance, each page is read from a cleaned-up copy; pages that still
    read poorly get a second, stronger clean-up pass and every line keeps the more
    confident reading. save_image(page_index, name, image) stores the cleaned copy."""
    failed: list[int] = []
    pages = [p for p in result.pages if p.index in page_images and not p.has_text_layer and not p.is_blank]
    local = decision.local_providers[0] if decision.local_providers else None

    if local is not None:
        for page in pages:
            if cancel.is_set():
                raise Cancelled()
            src = page_images[page.index]
            passes = [PRIMARY, STRONG] if auto_enhance else [None]
            regions: list = []
            try:
                for n, ps in enumerate(passes):
                    if n > 0 and not is_weak(regions):
                        break
                    if cancel.is_set():
                        raise Cancelled()
                    if ps is None:
                        img, variant = _prepare_for_ocr(src)
                    else:
                        img, variant = prepare(src, ps), ps.name
                    t0, start = time.perf_counter(), utcnow()
                    try:
                        res = local.analyze_page_image(img, page.index, f"p{page.index}" + (f"-{n}" if n else ""),
                                                       AnalyzeOptions(variant_id=variant))
                    finally:
                        _timing(result, f"recognition:{variant}", local.provider_id, t0, start)
                    regions = res.regions if n == 0 else merge_passes(regions, res.regions)
                    if ps is not None:
                        page.enhancement.append(f"Read pass {n + 1}: " + ", ".join(ps.steps))
                        if n == 0:
                            first_img = img
                            if save_image is not None:
                                page.enhanced_ref = save_image(page.index, ps.name, img)
                if auto_enhance and regions and hasattr(local, "recognize_line") \
                        and os.environ.get("ANALYZER_LINE_REREAD", "1") != "0":
                    t0, start = time.perf_counter(), utcnow()
                    improved = 0
                    try:
                        from . import tesseract_lines

                        second = tesseract_lines.read_line if tesseract_lines.available() else None
                        regions, improved = reread_lines(regions, first_img, local.recognize_line,
                                                         local.has_latin_reader(), cancel.is_set, second)
                    except ProviderError:
                        pass  # the page reading stands; re-reading is only an improvement
                    finally:
                        _timing(result, "recognition:line_reread", local.provider_id, t0, start)
                    if improved:
                        page.enhancement.append(f"{improved} weak or split line(s) read again from several edited "
                                                "copies (noise removed, contrast, levels, sharpened, darker)")
            except ProviderError as e:
                failed.append(page.index)
                page.issues.append(Issue(code=f"ocr_{e.code}", severity=Severity.ERROR, page_index=page.index,
                                         message=f"Text recognition failed on this page: {e.message}"))
                continue
            for i, r in enumerate(regions):
                r.id = f"p{page.index}-o{i:04d}"
            # OCR lines replace layout-only boxes; embedded-image regions stay.
            page.regions = [r for r in page.regions if r.source != RegionSource.LOCAL_LAYOUT] + regions
            for r in regions:
                if r.tier in (ConfidenceTier.HIGH, ConfidenceTier.MEDIUM):
                    reason = semantically_unusual(r.text)
                    if reason:
                        r.uncertainty = UncertaintyKind.SEMANTICALLY_UNUSUAL
                        r.warnings.append(f"Unusual content: {reason}.")
            if not regions:
                page.issues.append(Issue(code="no_text_found", severity=Severity.INFO, page_index=page.index,
                                         message="The OCR engine found no text on this page."))
            if local.provider_id not in result.providers_used:
                result.providers_used.append(local.provider_id)

    if decision.allowed and decision.providers:
        _cloud_second_opinion(result, pages, page_images, decision, cancel)
    return failed


def _cloud_second_opinion(result: DocumentResult, pages: list[Page], page_images: dict[int, np.ndarray],
                          decision: UploadDecision, cancel: threading.Event) -> None:
    cloud = decision.providers[0]
    cap, used = _cloud_cap(), 0
    targets: list[tuple[Page, Region, str]] = []
    for page in pages:
        for r in page.regions:
            if r.bbox is None or r.type == RegionType.IMAGE:
                continue
            if r.text is None:
                targets.append((page, r, "not_recognised"))
            elif r.tier == ConfidenceTier.LOW:
                targets.append((page, r, "low_confidence"))
    # worst first, so the cap spends calls where they matter
    targets.sort(key=lambda t: (t[1].confidence if t[1].confidence is not None else -1.0))
    skipped = max(0, len(targets) - cap)
    for page, region, why in targets[:cap]:
        if cancel.is_set():
            raise Cancelled()
        t0, start = time.perf_counter(), utcnow()
        try:
            res = cloud.analyze_region(page_images[page.index], region.bbox, AnalyzeOptions(variant_id="rendered_original"))
            used += 1
            result.uploaded_to_cloud = True
        except ProviderError as e:
            _timing(result, "cloud_second_opinion", cloud.provider_id, t0, start)
            if e.code not in ("invalid_coordinates", "engine_error"):
                result.uploaded_to_cloud = True  # the request was sent
            if e.code in ("rate_limited", "auth_failed"):
                result.warnings.append(Issue(code=f"cloud_{e.code}", severity=Severity.WARNING,
                                             message=f"Stopped cloud checks: {e.message}"))
                break
            region.warnings.append(f"Cloud check failed: {e.message}")
            continue
        _timing(result, "cloud_second_opinion", cloud.provider_id, t0, start)
        _merge(region, res.regions[0], why)
        if cloud.provider_id not in result.providers_used:
            result.providers_used.append(cloud.provider_id)
    if skipped:
        result.warnings.append(Issue(code="cloud_cap_reached", severity=Severity.INFO,
                                     message=f"{skipped} unclear region(s) were not sent to the cloud (limit {cap})."))


def _merge(local: Region, cloud: Region, why: str) -> None:
    local.warnings.append(f"Sent to {cloud.provider_id} ({why}).")
    if cloud.type != RegionType.UNKNOWN and local.type == RegionType.UNKNOWN:
        local.type, local.type_confidence = cloud.type, cloud.type_confidence
    cand = [TextCandidate(text=cloud.text or "", provider_id=cloud.provider_id, variant_id=cloud.variant_id)]
    cand += cloud.candidates
    if local.text is None:
        # Nothing local to compare against: adopt cloud reading, never above its own tier.
        local.text, local.tier, local.uncertainty = cloud.text, cloud.tier, cloud.uncertainty
        local.provider_id, local.model, local.variant_id = cloud.provider_id, cloud.model, cloud.variant_id
        local.source = RegionSource.PROVIDER
        local.candidates += cloud.candidates
        local.warnings += cloud.warnings
        return
    local.candidates += cand
    if cloud.uncertainty == UncertaintyKind.VISUALLY_UNREADABLE:
        local.uncertainty = UncertaintyKind.VISUALLY_UNREADABLE
        local.warnings.append("Cloud model could not read this region either.")
    elif _norm(cloud.text) == _norm(local.text):
        local.tier = ConfidenceTier.MEDIUM  # two independent engines agree; still not verified
        local.uncertainty = UncertaintyKind.NONE
        local.warnings.append("Cloud model reading matches.")
    else:
        local.tier = ConfidenceTier.LOW
        local.uncertainty = UncertaintyKind.PROVIDER_DISAGREEMENT
        local.warnings.append("Engines disagree; see candidates and review by eye.")
