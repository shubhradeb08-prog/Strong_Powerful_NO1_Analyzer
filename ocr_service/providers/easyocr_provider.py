"""EasyOCR adapter: free, open-source, runs on this machine, no account.

- Nothing leaves the machine (is_cloud=False).
- Default languages: Bengali + English (env EASYOCR_LANGS, comma separated).
- Models (~100-300 MB) are downloaded once to EASYOCR_MODEL_DIR, only when
  EASYOCR_ALLOW_DOWNLOAD=1. Otherwise the provider reports "not configured".
- EasyOCR is a printed-text recogniser. Its output is never marked
  handwriting-verified, and it does not classify printed vs handwritten.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Optional

import numpy as np

from ..domain.models import BBox, Region, RegionSource, RegionType, UncertaintyKind, Word
from ..domain.confidence import tier_for
from .base import (
    AnalyzeOptions,
    OcrProvider,
    ProviderError,
    ProviderInfo,
    ProviderResult,
    ProviderStatus,
)

PROVIDER_ID = "easyocr_local"
# EasyOCR scores run lower than cloud engines on correct text (observed on
# synthetic samples); these tiers are provisional until Stage 10 benchmarks.
EASYOCR_HIGH = 0.85
EASYOCR_MEDIUM = 0.55


def _langs() -> list[str]:
    raw = os.environ.get("EASYOCR_LANGS", "bn,en")
    return [x.strip() for x in raw.split(",") if x.strip()]


def _model_dir() -> Path:
    raw = os.environ.get("EASYOCR_MODEL_DIR", "").strip()
    return Path(raw) if raw else Path.home() / ".EasyOCR" / "model"


def _allow_download() -> bool:
    return os.environ.get("EASYOCR_ALLOW_DOWNLOAD", "").strip() in ("1", "true", "yes")


class EasyOcrProvider(OcrProvider):
    def __init__(self, reader_factory: Optional[Any] = None):
        """reader_factory(langs, model_dir, download) -> object with readtext(); injectable for tests."""
        self._factory = reader_factory
        self._reader = None
        self._en_reader: Any = None
        self._en_tried = False
        self._lock = threading.Lock()

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(
            provider_id=PROVIDER_ID,
            display_name=f"EasyOCR (on this computer, {'+'.join(_langs())})",
            destination="This computer only. Nothing is uploaded.",
            data_retention="No data leaves the machine.",
            supported_inputs=("image/png", "image/jpeg", "image/tiff", "image/bmp", "application/pdf"),
            max_pages=10_000,
            supports_handwriting=False,
            is_cloud=False,
        )

    # ---- configuration ---------------------------------------------------
    def _models_present(self) -> bool:
        d = _model_dir()
        return d.exists() and any(d.glob("*.pth"))

    def validate_configuration(self) -> ProviderStatus:
        if self._factory is None:
            try:
                import easyocr  # noqa: F401
            except Exception as e:
                return ProviderStatus(False, message="EasyOCR is not installed (pip install -r ocr_service/requirements-ocr.txt). "
                                                     f"Import failed: {type(e).__name__}: {str(e)[:200]}")
        if self._factory is None and not self._models_present() and not _allow_download():
            return ProviderStatus(False, message="EasyOCR models are not downloaded yet. Set EASYOCR_ALLOW_DOWNLOAD=1 once.",
                                  missing_settings=["EASYOCR_ALLOW_DOWNLOAD"])
        return ProviderStatus(True, message="Ready (local).")

    def health_check(self) -> ProviderStatus:
        st = self.validate_configuration()
        if not st.configured:
            return st
        try:
            self._get_reader()
            return ProviderStatus(True, healthy=True, message="Models loaded.")
        except ProviderError as e:
            return ProviderStatus(True, healthy=False, message=e.message)

    def _get_reader(self):
        with self._lock:
            if self._reader is None:
                langs, mdir, dl = _langs(), _model_dir(), _allow_download()
                try:
                    if self._factory is not None:
                        self._reader = self._factory(langs, mdir, dl)
                    else:
                        import easyocr

                        mdir.mkdir(parents=True, exist_ok=True)
                        self._reader = easyocr.Reader(langs, gpu=False, model_storage_directory=str(mdir),
                                                      download_enabled=dl, verbose=False)
                except MemoryError as e:
                    raise ProviderError("resource_exhausted", "Not enough memory to load the OCR models.") from e
                except Exception as e:
                    raise ProviderError("model_unavailable", f"Could not load EasyOCR models ({type(e).__name__}).") from e
            return self._reader

    def _get_en_reader(self):
        """English-only reader (english_g2 model): reads Latin lines far better than the Bengali model,
        which also covers English letters. None when the model is not installed."""
        with self._lock:
            if not self._en_tried:
                self._en_tried = True
                mdir, dl = _model_dir(), _allow_download()
                try:
                    if self._factory is not None:
                        self._en_reader = self._factory(["en"], mdir, dl)
                    elif (mdir / "english_g2.pth").exists() or dl:
                        import easyocr

                        self._en_reader = easyocr.Reader(["en"], gpu=False, model_storage_directory=str(mdir),
                                                         download_enabled=dl, verbose=False)
                except Exception:
                    self._en_reader = None  # line re-reading then uses the main reader only
            return self._en_reader

    def has_latin_reader(self) -> bool:
        return self._get_en_reader() is not None

    def recognize_line(self, crop: np.ndarray, latin: bool = False) -> tuple[str, float]:
        """Read one text line that is already cut out (no detection step). Returns (text, confidence)."""
        reader = (self._get_en_reader() if latin else None) or self._get_reader()
        h, w = crop.shape[:2]
        try:
            res = reader.recognize(crop, horizontal_list=[[0, w, 0, h]], free_list=[], detail=1, paragraph=False)
        except MemoryError as e:
            raise ProviderError("resource_exhausted", "Ran out of memory during OCR.") from e
        except Exception as e:
            raise ProviderError("engine_error", f"EasyOCR failed ({type(e).__name__}).") from e
        if not res:
            return "", 0.0
        _, text, conf = res[0]
        return " ".join(str(text).split()), min(1.0, max(0.0, float(conf)))

    # ---- recognition -----------------------------------------------------
    def analyze_page_image(self, image: np.ndarray, page_index: int, id_prefix: str,
                           options: AnalyzeOptions) -> ProviderResult:
        """Recognise text lines on a full page image (BGR). Coordinates map to this image."""
        reader = self._get_reader()
        h, w = image.shape[:2]
        try:
            # Lower detection thresholds find faint or thin strokes (measured on the benchmark set).
            raw = reader.readtext(image, detail=1, paragraph=False, low_text=0.3, text_threshold=0.6)
        except MemoryError as e:
            raise ProviderError("resource_exhausted", "Ran out of memory during OCR.") from e
        except Exception as e:
            raise ProviderError("engine_error", f"EasyOCR failed ({type(e).__name__}).") from e
        return ProviderResult(regions=self._to_regions(raw, w, h, page_index, id_prefix, options), model=self._model_name())

    def analyze_document(self, document: bytes, media_type: str, options: AnalyzeOptions) -> ProviderResult:
        raise ProviderError("unsupported", "EasyOCR works on page images; the pipeline renders pages first.")

    def analyze_region(self, image: np.ndarray, region: BBox, options: AnalyzeOptions) -> ProviderResult:
        h, w = image.shape[:2]
        x0, y0 = int(region.x0 * w), int(region.y0 * h)
        x1, y1 = max(x0 + 1, int(region.x1 * w)), max(y0 + 1, int(region.y1 * h))
        crop = image[y0:y1, x0:x1]
        res = self.analyze_page_image(crop, 0, "crop", options)
        # map crop coordinates back to page coordinates
        for r in res.regions:
            b = r.bbox
            r.bbox = BBox(x0=region.x0 + b.x0 * region.width, y0=region.y0 + b.y0 * region.height,
                          x1=region.x0 + b.x1 * region.width, y1=region.y0 + b.y1 * region.height)
        return res

    def _model_name(self) -> str:
        try:
            import easyocr

            ver = getattr(easyocr, "__version__", "?")
        except Exception:
            ver = "test"
        return f"easyocr {ver} [{','.join(_langs())}]"

    def _to_regions(self, raw: list, w: int, h: int, page_index: int, id_prefix: str,
                    options: AnalyzeOptions) -> list[Region]:
        out: list[Region] = []
        for item in raw:
            try:
                pts, text, conf = item
                xs = [float(p[0]) for p in pts]
                ys = [float(p[1]) for p in pts]
                conf = float(conf)
            except (TypeError, ValueError, IndexError):
                continue  # malformed engine item: skip rather than guess
            if not (0.0 <= conf <= 1.0):
                conf = min(1.0, max(0.0, conf))
            text = (text or "").strip()
            bbox = BBox.from_pixels(min(xs), min(ys), max(xs), max(ys), w, h)
            if bbox.width <= 0 or bbox.height <= 0:
                continue
            tier = tier_for(conf, EASYOCR_HIGH, EASYOCR_MEDIUM)
            r = Region(
                id=f"{id_prefix}-o{len(out):04d}", page_index=page_index,
                type=RegionType.UNKNOWN, bbox=bbox, text=text or None, confidence=round(conf, 4), tier=tier,
                uncertainty=UncertaintyKind.NONE if tier.value == "high" else UncertaintyKind.LOW_ENGINE_CONFIDENCE,
                source=RegionSource.PROVIDER, provider_id=PROVIDER_ID, model=self._model_name(),
                variant_id=options.variant_id, handwriting_verified=False, block_kind="line",
                words=[Word(text=text, bbox=bbox, confidence=round(conf, 4))] if text else [],
                warnings=["Read by a printed-text engine; if this is handwriting, verify it by eye."],
            )
            out.append(r)
        return out
