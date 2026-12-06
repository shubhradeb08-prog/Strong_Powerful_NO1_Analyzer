"""Processing pipeline (spec steps 1-15) with progress, cancellation and
partial results.

Stages 7-8 (cloud recognition) run only after explicit consent and a
configured provider; until Stage 5 there are none, so those stages are
recorded as skipped. Nothing is invented to fill the gap: regions found
by local layout keep text=None and tier=unknown.
"""
from __future__ import annotations

import hashlib
import threading
import time
from contextlib import contextmanager
from typing import Callable, Optional

import cv2
import numpy as np

from .config import Settings
from .docx.reader import DocxError, extract_docx
from .domain.confidence import rank_for_review
from .domain.models import (
    ConfidenceTier,
    DocumentResult,
    ExtractedField,
    Issue,
    JobStatus,
    Page,
    ProcessingOptions,
    RegionSource,
    RegionType,
    Severity,
    StageTiming,
    utcnow,
)
from .domain.reading_order import assign_reading_order
from .forms.fields import detect_checkboxes, extract_fields, label_checkboxes
from .forms.nid import refine as refine_nid
from .pdf.reader import PdfError, has_meaningful_text, open_pdf, render_page, text_regions
from .preprocessing.deskew import estimate_skew
from .preprocessing.detect import detect_blocks, page_issues
from .preprocessing.loader import ImageLoadError, LoadedImage, load_images
from .preprocessing.quality import compute_quality
from .preprocessing.auto_enhance import Adjustments, apply_adjustments
from .preprocessing.variants import plan_variants, run_plan
from .providers.registry import ProviderRegistry, check_upload_consent
from .providers.routing import Cancelled, run_recognition
from .storage import Storage
from .text.bengali import tidy as tidy_bengali
from .validation import Detected
from .version import FIELDS_VERSION, VERSION

STAGES = [
    ("register", 2),
    ("metadata", 5),
    ("render", 15),
    ("quality", 30),
    ("variants", 55),
    ("layout", 70),
    ("recognition", 80),
    ("merge", 88),
    ("review_ranking", 93),
    ("fields_tables", 95),
    ("save", 100),
]
_PROGRESS = dict(STAGES)

ProgressFn = Callable[[str, float, Optional[str]], None]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Pipeline:
    def __init__(self, settings: Settings, storage: Storage, registry: ProviderRegistry):
        self.settings = settings
        self.storage = storage
        self.registry = registry

    # ---- helpers -------------------------------------------------------
    @contextmanager
    def _stage(self, result: DocumentResult, name: str, progress: ProgressFn, cancel: threading.Event):
        if cancel.is_set():
            raise Cancelled()
        start_wall = utcnow()
        t0 = time.perf_counter()
        progress(name, _PROGRESS.get(name, 0) * 0.99, None)
        yield
        result.timings.append(
            StageTiming(stage=name, started_at=start_wall, duration_ms=round((time.perf_counter() - t0) * 1000, 2))
        )
        progress(name, _PROGRESS.get(name, 0), None)

    def _save_png(self, document_id: str, kind: str, name: str, img: np.ndarray) -> str:
        ok, buf = cv2.imencode(".png", img)
        if not ok:
            raise RuntimeError("png encode failed")
        return self.storage.write_new(document_id, kind, name, buf.tobytes())

    # ---- main ------------------------------------------------------------
    def run(
        self,
        result: DocumentResult,
        data: bytes,
        detected: Detected,
        options: ProcessingOptions,
        progress: ProgressFn,
        cancel: threading.Event,
    ) -> DocumentResult:
        result.status = JobStatus.RUNNING
        doc_id = result.document_id
        try:
            with self._stage(result, "register", progress, cancel):
                pass  # original stored and validated by the caller

            # images held in memory only for this run
            page_images: dict[int, np.ndarray] = {}
            page_dpi: dict[int, Optional[float]] = {}

            with self._stage(result, "metadata", progress, cancel):
                result.metadata["kind"] = detected.kind
                result.metadata["analyzer_version"] = VERSION
                result.metadata["fields_version"] = FIELDS_VERSION

            with self._stage(result, "render", progress, cancel):
                if detected.kind == "pdf":
                    self._render_pdf(result, data, options, page_images, page_dpi, cancel)
                elif detected.kind == "image":
                    self._load_image(result, data, page_images, page_dpi)
                elif detected.kind == "docx":
                    self._load_docx(result, data)

            with self._stage(result, "quality", progress, cancel):
                for idx, img in page_images.items():
                    self._quality(result.pages[idx], img, page_dpi.get(idx))
                    if cancel.is_set():
                        raise Cancelled()

            with self._stage(result, "variants", progress, cancel):
                if options.generate_variants:
                    for idx, img in page_images.items():
                        if cancel.is_set():
                            raise Cancelled()
                        page = result.pages[idx]
                        if page.is_blank:
                            continue
                        self._variants(doc_id, page, img)

            with self._stage(result, "layout", progress, cancel):
                if options.detect_layout:
                    for idx, img in page_images.items():
                        page = result.pages[idx]
                        if page.has_text_layer or page.is_blank:
                            continue
                        try:
                            page.regions.extend(detect_blocks(img, idx, f"p{idx}"))
                        except Exception as e:
                            page.issues.append(Issue(code="layout_failed", severity=Severity.WARNING,
                                                     message="Local layout detection failed on this page.",
                                                     page_index=idx, details={"error": type(e).__name__}))

            recognition_failed: list[int] = []
            with self._stage(result, "recognition", progress, cancel):
                decision = check_upload_consent(self.registry, options.provider_ids or [], options.allow_cloud_upload)
                needs_ocr = [p.index for p in result.pages if not p.has_text_layer and not p.is_blank
                             and p.index in page_images]
                if needs_ocr and (decision.local_providers or decision.allowed):
                    if options.adjustments:
                        adj = Adjustments.from_dict(options.adjustments)
                        if not adj.is_neutral():
                            for idx in needs_ocr:
                                page_images[idx] = apply_adjustments(page_images[idx], adj)
                                result.pages[idx].enhancement.append("Your adjustments: " + ", ".join(adj.describe()))

                    def save_enhanced(idx: int, name: str, img: np.ndarray) -> Optional[str]:
                        try:
                            return self._save_png(doc_id, "variants", f"page_{idx:04d}_{name}.png", img)
                        except Exception:
                            return None

                    recognition_failed = run_recognition(result, page_images, decision, cancel,
                                                         auto_enhance=options.auto_enhance, save_image=save_enhanced)
                elif needs_ocr:
                    result.warnings.append(Issue(
                        code="text_not_recognised", severity=Severity.INFO,
                        message=f"{decision.reason} {len(needs_ocr)} page(s) have no text layer, "
                                "so their text has not been recognised.",
                        details={"pages": needs_ocr}))

            with self._stage(result, "merge", progress, cancel):
                for page in result.pages:
                    for r in page.regions:
                        if r.source != RegionSource.PROVIDER:
                            continue  # typed text (Word, PDF text layer) is kept exactly
                        if r.text and not r.human_verified:
                            fixed = tidy_bengali(r.text)
                            if fixed != r.text:
                                r.warnings.append("Removed letter marks that cannot stand there "
                                                  "(they showed as broken letters).")
                                r.text = fixed
                        for c in r.candidates:
                            c.text = tidy_bengali(c.text)
                    page.regions = assign_reading_order(page.regions)

            with self._stage(result, "review_ranking", progress, cancel):
                rank_for_review(result.all_regions())

            with self._stage(result, "fields_tables", progress, cancel):
                if options.extract_fields:
                    for page in result.pages:
                        if cancel.is_set():
                            raise Cancelled()
                        try:
                            boxes = []
                            if page.index in page_images and not page.is_blank:
                                boxes = detect_checkboxes(page_images[page.index], page.index)
                                page.regions.extend(boxes)
                            page_fields = extract_fields(page)
                            page_fields += refine_nid(page, page_fields)
                            result.fields.extend(page_fields)
                            result.fields.extend(label_checkboxes(page, boxes))
                            page.regions = assign_reading_order(page.regions)
                        except Exception as e:
                            page.issues.append(Issue(code="fields_failed", severity=Severity.WARNING,
                                                     message="Form field extraction failed on this page.",
                                                     page_index=page.index, details={"error": type(e).__name__}))
                    restore_kept_fields(result)
                    rank_for_review(result.all_regions())

            failed_pages = [p for p in result.pages if p.status == JobStatus.FAILED] + recognition_failed
            for p in result.pages:
                if p.status != JobStatus.FAILED:
                    p.status = JobStatus.COMPLETED
            result.status = JobStatus.PARTIAL if failed_pages else JobStatus.COMPLETED
        except Cancelled:
            result.status = JobStatus.CANCELLED
            result.warnings.append(Issue(code="cancelled", severity=Severity.WARNING,
                                         message="Processing was cancelled; results are partial."))
        except (PdfError, ImageLoadError, DocxError) as e:
            result.status = JobStatus.FAILED
            result.errors.append(Issue(code=e.code, severity=Severity.ERROR, message=e.message))
        except MemoryError:
            result.status = JobStatus.FAILED
            result.errors.append(Issue(code="out_of_memory", severity=Severity.ERROR,
                                       message="Ran out of memory. Try a lower render DPI or fewer pages."))
        except Exception as e:  # unexpected: keep partial data, never log document text
            result.status = JobStatus.PARTIAL if result.pages else JobStatus.FAILED
            result.errors.append(Issue(code="internal_error", severity=Severity.ERROR,
                                       message="Unexpected processing error.", details={"error": type(e).__name__}))
        result.page_count = result.page_count or len(result.pages)
        result.completed_at = utcnow()
        self.storage.save_result(result)
        progress("save", 100.0, result.status.value)
        return result

    # ---- per-format loading ---------------------------------------------
    def _render_pdf(self, result, data, options, page_images, page_dpi, cancel) -> None:
        doc, info = open_pdf(data, self.settings.max_pages)
        try:
            result.page_count = info.page_count
            result.metadata.update({"pdf": info.metadata, "pdf_repaired": info.repaired})
            if info.repaired:
                result.warnings.append(Issue(code="pdf_repaired", severity=Severity.WARNING,
                                             message="The PDF structure was damaged and had to be repaired."))
            dpi = min(options.render_dpi, self.settings.render_dpi) if options.render_dpi else self.settings.render_dpi
            for i in range(info.page_count):
                if cancel.is_set():
                    raise Cancelled()
                page = Page(index=i)
                result.pages.append(page)
                try:
                    pg = doc.load_page(i)
                    page.width_pt, page.height_pt = float(pg.rect.width), float(pg.rect.height)
                    page.rotation_deg = int(pg.rotation)
                    regions = text_regions(pg, i, f"p{i}")
                    page.has_text_layer = has_meaningful_text(regions)
                    page.regions.extend(regions)
                    img = render_page(pg, dpi, self.settings.max_pixels)
                    page.width_px, page.height_px = int(img.shape[1]), int(img.shape[0])
                    page.rendered_ref = self._save_png(result.document_id, "rendered", f"page_{i:04d}.png", img)
                    page_images[i] = img
                    page_dpi[i] = float(dpi)
                    page.status = JobStatus.RUNNING
                except Cancelled:
                    raise
                except Exception as e:
                    page.status = JobStatus.FAILED
                    page.issues.append(Issue(code="page_render_failed", severity=Severity.ERROR,
                                             message="This page could not be read.", page_index=i,
                                             details={"error": type(e).__name__}))
        finally:
            doc.close()

    def _load_image(self, result, data, page_images, page_dpi) -> None:
        frames: list[LoadedImage] = load_images(data, self.settings.max_pixels, self.settings.max_pages)
        result.page_count = len(frames)
        for f in frames:
            i = f.frame_index
            page = Page(index=i, rotation_deg=f.rotation_deg,
                        orientation_tier=ConfidenceTier.HIGH if f.exif_orientation != 1 else ConfidenceTier.UNKNOWN,
                        width_px=int(f.bgr.shape[1]), height_px=int(f.bgr.shape[0]),
                        original_ref=result.original_ref, status=JobStatus.RUNNING)
            page.rendered_ref = self._save_png(result.document_id, "rendered", f"page_{i:04d}.png", f.bgr)
            result.pages.append(page)
            page_images[i] = f.bgr
            page_dpi[i] = f.dpi

    def _load_docx(self, result, data) -> None:
        regions, issues, meta = extract_docx(data, "p0")
        page = Page(index=0, has_text_layer=True, regions=regions, issues=issues, status=JobStatus.RUNNING)
        page.is_blank = not regions
        result.pages.append(page)
        result.page_count = 1
        result.metadata["docx"] = meta
        result.metadata["note"] = "DOCX has no fixed pages; content is reported as one logical page."

    # ---- analysis --------------------------------------------------------
    def _quality(self, page: Page, img: np.ndarray, dpi: Optional[float]) -> None:
        q = compute_quality(img, dpi)
        page.quality = q
        skew = estimate_skew(img)
        page.deskew_angle_deg = skew.angle_deg
        issues = page_issues(page.index, q, skew, page.rotation_deg)
        page.is_blank = any(i.code == "blank_page" for i in issues)
        page.issues.extend(issues)

    def _variants(self, doc_id: str, page: Page, img: np.ndarray) -> None:
        skew = estimate_skew(img)
        for n, plan in enumerate(plan_variants(img, page.quality, skew)):
            vid = f"p{page.index}-v{n}"
            vi = run_plan(vid, page.index, img, page.quality, plan)
            if vi.image is not None:
                vi.meta.image_ref = self._save_png(doc_id, "variants", f"{vid}_{plan.purpose}.png", vi.image)
            page.variants.append(vi.meta)


def refresh_fields(result: DocumentResult) -> bool:
    """Finds the form fields and suggestions again with this version's rules, from the text already read.

    Used when a document read by an older version is opened, so it gets the newer suggestions without being
    read again. Fields a person has set are kept as they are. Returns True when the fields were refreshed."""
    if result.metadata.get("fields_version") == FIELDS_VERSION or result.metadata.get("kind") == "docx":
        return False
    if result.status not in (JobStatus.COMPLETED, JobStatus.PARTIAL) or not result.pages:
        return False
    kept = {f.id: f for f in result.fields if f.human_verified}
    fresh: list = []
    for page in result.pages:
        if page.is_blank:
            continue
        boxes = [r for r in page.regions if r.type == RegionType.CHECKBOX]
        page_fields = extract_fields(page)
        page_fields += refine_nid(page, page_fields)
        fresh += page_fields + label_checkboxes(page, boxes)
    ids = {f.id for f in fresh}
    result.fields = [kept.get(f.id, f) for f in fresh] + [f for i, f in kept.items() if i not in ids]
    rank_for_review(result.all_regions())
    result.metadata["fields_version"] = FIELDS_VERSION
    result.metadata["fields_refreshed"] = True
    return True


def restore_kept_fields(result: DocumentResult) -> None:
    """After reading again: puts back the values the person had set, on the field with the same key."""
    from .forms.apply import apply_field_value

    for k in result.metadata.pop("keep_fields", None) or []:
        f = next((x for x in result.fields if x.key == k["key"] and x.page_index == k.get("page_index", 0)), None) \
            or next((x for x in result.fields if x.key == k["key"]), None)
        if f is None:
            f = ExtractedField(id=f"kept-{k['key']}", page_index=k.get("page_index", 0), label=k.get("label") or k["key"],
                               key=k["key"])
            result.fields.append(f)
        if f.value != k["value"] or not f.human_verified:
            apply_field_value(result, f, k["value"], note=f"Field {f.label}, kept from before reading again")
        f.warnings.append("Kept from before reading again (set by you).")
