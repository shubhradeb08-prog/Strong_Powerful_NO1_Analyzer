"""FastAPI service. Binds to localhost by default; see README for running."""
from __future__ import annotations

import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field, ValidationError as PydanticValidationError

from ..config import Settings, load_settings
from ..domain.models import (
    Correction,
    DocumentResult,
    ProcessingOptions,
    RegionSource,
    UncertaintyKind,
    ConfidenceTier,
)
from ..domain.confidence import rank_for_review
from ..export.basic import to_csv, to_json, to_txt
from ..export.rich import ExportError, to_docx, to_searchable_pdf
from ..jobs import JobManager
from ..forms.apply import apply_field_value
from ..pipeline import Pipeline, refresh_fields, sha256
from ..version import VERSION
from ..providers.registry import ConsentError, ProviderRegistry, build_default_registry, check_upload_consent
from ..storage import Storage, StorageError, new_id, safe_display_name
from ..validation import ValidationError, validate_upload

log = logging.getLogger("analyzer")


class GeminiKeyIn(BaseModel):
    api_key: str


class ConvertIn(BaseModel):
    text: str = Field(max_length=200_000)
    to: str = "auto"  # "bijoy" (SutonnyMJ), "unicode", or "auto" (whichever the text is not)


class RenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class FieldValueIn(BaseModel):
    value: Optional[str] = None  # empty: use the field's suggestion


class DateFormatIn(BaseModel):
    format: str


class CorrectionIn(BaseModel):
    region_id: str
    new_text: Optional[str]
    note: Optional[str] = None


def create_app(settings: Optional[Settings] = None, registry: Optional[ProviderRegistry] = None) -> FastAPI:
    settings = settings or load_settings()
    storage = Storage(settings.data_dir)
    registry = registry if registry is not None else build_default_registry()
    pipeline = Pipeline(settings, storage, registry)
    jobs = JobManager(pipeline)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        jobs.shutdown()

    app = FastAPI(title="Document Analyzer / Extractor service", version=VERSION, lifespan=lifespan)
    app.state.settings = settings

    from fastapi import Request
    from fastapi.responses import JSONResponse

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        # The traceback goes to the service log (no document text is logged by our code);
        # the app gets a plain message instead of a bare "500".
        log.exception("unexpected error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": {
            "code": "internal_error",
            "message": f"The analysis service hit an unexpected problem ({type(exc).__name__}). "
                       "Please send a problem report from Settings."}})
    cors = [o.strip() for o in os.environ.get("ANALYZER_CORS_ORIGINS", "").split(",") if o.strip()]
    if cors:  # only for browser-based development; the desktop app needs no CORS
        from fastapi.middleware.cors import CORSMiddleware

        app.add_middleware(CORSMiddleware, allow_origins=cors, allow_methods=["*"], allow_headers=["*"])
    app.state.storage = storage
    app.state.jobs = jobs
    app.state.registry = registry

    def _doc(document_id: str) -> DocumentResult:
        try:
            res = storage.load_result(document_id)
        except StorageError:
            raise HTTPException(400, "invalid document id")
        if res is None:
            raise HTTPException(404, "result not ready or document not found")
        try:
            refresh_fields(res)  # read by an older version: newer suggestions, in memory until something is saved
        except Exception as e:  # the stored result stays usable as it was
            log.warning("field refresh failed: %s", type(e).__name__)
        return res

    from ..loan.check import TemplateStore
    from .loan_routes import register as register_loan_routes

    register_loan_routes(app, TemplateStore(settings.data_dir / "_templates"), _doc)

    from ..loansuite.setup_book import ProfileStore
    from .loansuite_routes import register as register_loansuite_routes

    register_loansuite_routes(app, ProfileStore(settings.data_dir / "_loansuite"), _doc)

    from .ai_bridge_routes import register as register_ai_bridge

    register_ai_bridge(app, _doc, storage)

    @app.get("/health")
    def health():
        from ..providers import tesseract_lines

        return {"status": "ok", "version": VERSION, "providers_configured": sum(1 for p in registry.describe() if p["configured"]),
                "bengali_second_reader": tesseract_lines.available()}

    @app.get("/providers")
    def providers():
        return {"providers": registry.describe(),
                "note": "Local providers keep documents on this computer. Cloud providers receive data only "
                        "when a request sets allow_cloud_upload=true and names them."}

    @app.post("/text/convert")
    def convert_text(body: ConvertIn):
        """Unicode Bengali <-> SutonnyMJ (Bijoy) codes. Runs on this computer; nothing is stored."""
        from ..text.bijoy import DEFAULT_BIJOY_FONT, bijoy_to_unicode, looks_like_bijoy, unicode_to_bijoy

        to = body.to.lower()
        if to == "auto":
            to = "unicode" if looks_like_bijoy(body.text) else "bijoy"
        if to not in ("bijoy", "unicode"):
            raise HTTPException(400, "to must be bijoy, unicode or auto")
        out = unicode_to_bijoy(body.text) if to == "bijoy" else bijoy_to_unicode(body.text)
        return {"text": out, "to": to,
                "font": DEFAULT_BIJOY_FONT if to == "bijoy" else "any Unicode Bengali font (Nikosh, Kalpurush, Nirmala UI)"}

    from .. import dates as _dates

    _dates.load(settings.data_dir / "_prefs.json")

    @app.get("/settings/date-format")
    def get_date_format():
        return {"format": _dates.current(), "choices": list(_dates.FORMATS), "example": _dates.fmt("2026-12-31")}

    @app.put("/settings/date-format")
    def put_date_format(body: DateFormatIn):
        try:
            f = _dates.set_format(body.format)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"format": f, "choices": list(_dates.FORMATS), "example": _dates.fmt("2026-12-31")}

    @app.get("/settings/cloud")
    def cloud_settings():
        """Whether a Gemini key is set and whether the app may change it. The key itself is never returned."""
        from ..settings_file import settings_path

        p = settings_path()
        return {"gemini_key_set": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
                "settings_editable": p is not None,
                "settings_file": str(p) if p else None}

    def _settings_file():
        from ..settings_file import settings_path

        p = settings_path()
        if p is None:
            raise HTTPException(409, {"code": "not_editable",
                                      "message": "This service reads its key from the environment or .env file. "
                                                 "Set GEMINI_API_KEY there and restart the service."})
        return p

    # PUT/DELETE with a JSON body: a web page cannot send these to the local service
    # without a CORS preflight, which the service does not allow.
    @app.put("/settings/gemini-key")
    def set_gemini_key(body: GeminiKeyIn):
        from ..settings_file import SettingsFileError, set_value

        key = body.api_key.strip()
        if not (20 <= len(key) <= 200) or any(c.isspace() for c in key) or not key.isascii():
            raise HTTPException(400, {"code": "invalid_key",
                                      "message": "That does not look like a Gemini API key. Copy the whole key "
                                                 "from Google AI Studio (it usually starts with AIza)."})
        path = _settings_file()
        try:
            set_value(path, "GEMINI_API_KEY", key)
        except (OSError, SettingsFileError):
            raise HTTPException(500, {"code": "save_failed", "message": "Could not save the settings file."})
        os.environ["GEMINI_API_KEY"] = key
        log.info("gemini key updated")
        status = None
        try:
            status = registry.get("gemini_cloud").health_check()
        except Exception:  # registry without Gemini (tests) or network trouble
            pass
        return {"ok": True, "verified": bool(status and status.healthy),
                "message": status.message if status else "Saved."}

    @app.delete("/settings/gemini-key")
    def remove_gemini_key():
        from ..settings_file import SettingsFileError, set_value

        path = _settings_file()
        try:
            set_value(path, "GEMINI_API_KEY", None)
        except (OSError, SettingsFileError):
            raise HTTPException(500, {"code": "save_failed", "message": "Could not save the settings file."})
        os.environ.pop("GEMINI_API_KEY", None)
        log.info("gemini key removed")
        return {"ok": True}

    @app.get("/diagnostics")
    def diagnostics():
        """For problem reports: versions, folders, reader status and the end of the service log.
        The log holds ids, sizes and errors only, never document text or keys."""
        import platform
        import sys as _sys
        from pathlib import Path as _Path

        log_tail: list[str] = []
        for h in logging.getLogger().handlers:
            fn = getattr(getattr(h, "stream", None), "name", None)
            if isinstance(fn, str) and fn.endswith(".log") and _Path(fn).exists():
                log_tail = _Path(fn).read_text(encoding="utf-8", errors="replace").splitlines()[-60:]
                break
        return {"service_version": app.version, "python": _sys.version.split()[0], "os": platform.platform(),
                "frozen": bool(getattr(_sys, "frozen", False)), "data_dir": str(settings.data_dir),
                "providers": [{k: p[k] for k in ("provider_id", "configured", "message")} for p in registry.describe()],
                "log_tail": log_tail}

    @app.post("/documents", status_code=202)
    async def upload(
        file: UploadFile = File(...),
        options: Optional[str] = Form(default=None),
        idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    ):
        existing = jobs.find_idempotent(idempotency_key)
        if existing:
            return {"document_id": existing.document_id, "job_id": existing.job_id, "idempotent_replay": True}
        try:
            opts = ProcessingOptions.model_validate(json.loads(options)) if options else ProcessingOptions()
        except (json.JSONDecodeError, PydanticValidationError) as e:
            raise HTTPException(422, f"invalid options: {type(e).__name__}")
        data = await file.read(settings.max_file_bytes + 1)
        try:
            detected = validate_upload(data, settings)
        except ValidationError as e:
            raise HTTPException(415 if e.code == "unsupported_format" else 400, {"code": e.code, "message": e.message})
        if opts.provider_ids is None:  # default: local engines that are ready
            opts.provider_ids = [p.provider_id for p in registry.all()
                                 if not p.info.is_cloud and p.validate_configuration().configured]
        try:
            decision = check_upload_consent(registry, opts.provider_ids, opts.allow_cloud_upload)
        except ConsentError as e:
            raise HTTPException(400, {"code": e.code, "message": e.message})
        cloud_selected = [pid for pid in opts.provider_ids if registry.get(pid).info.is_cloud]
        if cloud_selected and not decision.allowed:
            raise HTTPException(400, {"code": "consent_required",
                                      "message": "A cloud provider was selected but upload was not approved "
                                                 "(set allow_cloud_upload to true after showing the user the "
                                                 "provider, destination and data retention)."})

        doc_id = new_id()
        ext = {"pdf": "pdf", "docx": "docx"}.get(detected.kind, detected.media_type.split("/")[-1])
        original_ref = storage.write_new(doc_id, "original", f"original.{ext}", data)
        result = DocumentResult(
            document_id=doc_id, filename=safe_display_name(file.filename or "document"),
            media_type=detected.media_type, size_bytes=len(data), sha256=sha256(data), original_ref=original_ref,
        )
        job = jobs.submit(new_id(), result, data, detected, opts, idempotency_key)
        log.info("document registered id=%s type=%s bytes=%d", doc_id, detected.media_type, len(data))
        return {"document_id": doc_id, "job_id": job.job_id, "idempotent_replay": False}

    @app.get("/jobs/{job_id}")
    def job_status(job_id: str):
        j = jobs.get(job_id)
        if not j:
            raise HTTPException(404, "job not found")
        return j

    @app.post("/jobs/{job_id}/cancel")
    def cancel(job_id: str):
        if not jobs.get(job_id):
            raise HTTPException(404, "job not found")
        return {"cancel_requested": jobs.cancel(job_id)}

    @app.get("/documents/{document_id}/result")
    def get_result(document_id: str):
        return _doc(document_id)

    @app.get("/documents/{document_id}/review")
    def review_queue(document_id: str, limit: int = 50):
        res = _doc(document_id)
        ranked = rank_for_review(res.all_regions())
        return {"document_id": document_id, "regions": ranked[: max(1, min(limit, 500))]}

    @app.post("/documents/{document_id}/corrections")
    def correct(document_id: str, body: CorrectionIn):
        res = _doc(document_id)
        target = next((r for r in res.all_regions() if r.id == body.region_id), None)
        if target is None:
            raise HTTPException(404, "region not found")
        res.corrections.append(Correction(region_id=target.id, previous_text=target.text,
                                          new_text=body.new_text, note=body.note))
        target.text = body.new_text
        target.human_verified = True
        target.uncertainty = UncertaintyKind.NONE
        target.tier = ConfidenceTier.HIGH
        target.warnings.append("Text set by human correction.")
        target.suggestion = None
        was = res.metadata.get("fields_refreshed")
        res.metadata["fields_version"] = None  # fields built from this line (the NID address) follow the change
        refresh_fields(res)
        res.metadata["fields_refreshed"] = was
        storage.save_result(res)  # new version; earlier versions are kept
        return {"ok": True, "corrections": len(res.corrections)}

    @app.post("/documents/{document_id}/fields/{field_id}/value")
    def set_field_value(document_id: str, field_id: str, body: FieldValueIn):
        """Accept the suggested spelling (no value given) or set the field to the value typed by the person.
        The source line is corrected too, and the change is kept in the corrections history."""
        res = _doc(document_id)
        f = next((x for x in res.fields if x.id == field_id), None)
        if f is None:
            raise HTTPException(404, "field not found")
        new = " ".join((body.value or "").split())[:300] or (f.suggestion.value if f.suggestion else "")
        if not new:
            raise HTTPException(400, "give a value; this field has no suggestion")
        apply_field_value(res, f, new)
        storage.save_result(res)
        return {"ok": True, "field": f.model_dump()}

    from ..vault.store import VaultStore

    vault = VaultStore(settings.data_dir / "_vault")

    @app.get("/documents/{document_id}/suggest-name")
    def suggest_doc_name(document_id: str):
        """A name from the document's type and key topic (circulars: topic + ref + date + regulator ref)."""
        from ..naming import suggest_name

        res = _doc(document_id)
        return suggest_name(res, vault.categories())

    @app.post("/documents/{document_id}/name")
    def rename_doc(document_id: str, body: RenameIn):
        """Rename the document in the app. The stored original file is not changed."""
        from ..naming import safe_name

        res = _doc(document_id)
        ext = ("." + res.filename.rsplit(".", 1)[1]) if "." in res.filename else ""
        name = body.name.strip()
        if ext and not name.lower().endswith(ext.lower()):
            name += ext
        name = safe_name(name[: -len(ext)] if ext else name, ext)
        if res.renamed_from is None:
            res.renamed_from = res.filename
        res.filename = name
        storage.save_result(res)
        return {"ok": True, "filename": name, "renamed_from": res.renamed_from}

    @app.get("/documents/{document_id}/original")
    def original_file(document_id: str):
        """The uploaded file, unchanged, offered under the document's current name."""
        res = _doc(document_id)
        try:
            path = storage.resolve_ref(res.original_ref)
        except StorageError:
            raise HTTPException(400, "bad reference")
        return FileResponse(path, media_type=res.media_type, filename=res.filename)

    @app.get("/documents/{document_id}/export/{fmt}")
    def export(document_id: str, fmt: str, bengali_font: str = "unicode"):
        res = _doc(document_id)
        if fmt == "json":
            return Response(to_json(res), media_type="application/json")
        if fmt == "txt":
            return PlainTextResponse(to_txt(res))
        if fmt == "csv":
            return Response(to_csv(res), media_type="text/csv")
        if fmt == "docx":
            return Response(to_docx(res, bengali_font), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        if fmt == "pdf":
            try:
                data, warns = to_searchable_pdf(res, storage)
            except ExportError as e:
                raise HTTPException(400, str(e))
            return Response(data, media_type="application/pdf",
                            headers={"X-Export-Warnings": " | ".join(warns).encode("ascii", "replace").decode()})
        raise HTTPException(400, "supported formats: json, txt, csv, docx, pdf")

    @app.get("/documents/{document_id}/pages/{page_index}/image")
    def page_image(document_id: str, page_index: int, variant: str = "original"):
        """The page as rendered, or with variant=enhanced the cleaned-up copy the text was read from."""
        res = _doc(document_id)
        page = next((p for p in res.pages if p.index == page_index), None)
        ref = page.enhanced_ref if page is not None and variant == "enhanced" else (page.rendered_ref if page else None)
        if page is None or not ref:
            raise HTTPException(404, "page image not available")
        try:
            path = storage.resolve_ref(ref)
        except StorageError:
            raise HTTPException(400, "bad reference")
        if not path.exists():
            raise HTTPException(410, "page image was cleaned up; reprocess the document to recreate it")
        return FileResponse(path, media_type="image/png")

    @app.post("/documents/{document_id}/pages/{page_index}/preview")
    def preview_adjustments(document_id: str, page_index: int, adjustments: Optional[dict] = None,
                            max_side: int = 1400):
        """The page with the given Adjust-panel settings applied, as a PNG (nothing is saved)."""
        import cv2
        import numpy as np

        from ..preprocessing.auto_enhance import Adjustments, apply_adjustments

        res = _doc(document_id)
        page = next((p for p in res.pages if p.index == page_index), None)
        if page is None or not page.rendered_ref:
            raise HTTPException(404, "page image not available")
        try:
            path = storage.resolve_ref(page.rendered_ref)
        except StorageError:
            raise HTTPException(400, "bad reference")
        if not path.exists():
            raise HTTPException(410, "page image was cleaned up; reprocess the document to recreate it")
        img = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise HTTPException(500, "could not read the page image")
        side = max(300, min(int(max_side), 2400))
        f = min(1.0, side / max(img.shape[:2]))
        if f < 1.0:
            img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        adj = Adjustments.from_dict(adjustments)
        if adj.upscale > 1:
            adj.upscale = 1.0  # a preview never needs more pixels
        out = apply_adjustments(img, adj)
        ok, buf = cv2.imencode(".png", out)
        return Response(buf.tobytes(), media_type="image/png")

    @app.post("/documents/{document_id}/reprocess", status_code=202)
    def reprocess(document_id: str, options: Optional[ProcessingOptions] = None):
        """Re-extract from the stored original (e.g. after installing OCR or with cloud checks).
        Earlier result versions and the correction history are kept."""
        prev = _doc(document_id)
        opts = options or ProcessingOptions()
        if opts.provider_ids is None:
            opts.provider_ids = [p.provider_id for p in registry.all()
                                 if not p.info.is_cloud and p.validate_configuration().configured]
        try:
            decision = check_upload_consent(registry, opts.provider_ids, opts.allow_cloud_upload)
        except ConsentError as e:
            raise HTTPException(400, {"code": e.code, "message": e.message})
        if any(registry.get(pid).info.is_cloud for pid in opts.provider_ids) and not decision.allowed:
            raise HTTPException(400, {"code": "consent_required", "message": "Cloud upload was not approved."})
        data = storage.resolve_ref(prev.original_ref).read_bytes()
        detected = validate_upload(data, settings)
        storage.cleanup_temporary(document_id)
        result = DocumentResult(
            document_id=document_id, filename=prev.filename, media_type=prev.media_type, size_bytes=prev.size_bytes,
            sha256=prev.sha256, original_ref=prev.original_ref, corrections=prev.corrections,
            metadata={"reprocessed_from_version": True,
                      # values a person set (typed, suggestion used, or chosen from AI answers) are put back
                      # after the new reading, so reading again never loses them
                      "keep_fields": [{"key": f.key, "value": f.value, "label": f.label, "page_index": f.page_index,
                                       "warnings": f.warnings[-2:]}
                                      for f in prev.fields if f.human_verified and f.key and f.value],
                      **({"ai_answers": prev.metadata["ai_answers"]} if prev.metadata.get("ai_answers") else {})},
        )
        job = jobs.submit(new_id(), result, data, detected, opts)
        return {"document_id": document_id, "job_id": job.job_id}

    @app.post("/documents/{document_id}/cleanup")
    def cleanup(document_id: str):
        try:
            storage.cleanup_temporary(document_id)
        except StorageError:
            raise HTTPException(400, "invalid document id")
        return {"ok": True, "removed": ["rendered", "variants"]}

    @app.delete("/documents/{document_id}")
    def delete(document_id: str):
        try:
            jobs.forget_document(document_id)
            removed = storage.delete(document_id)
        except StorageError:
            raise HTTPException(400, "invalid document id")
        if not removed:
            raise HTTPException(404, "document not found")
        return {"deleted": True}

    _summary_cache: dict[str, tuple[str, dict]] = {}

    def _summaries() -> list[dict]:
        """Summaries of stored documents, newest first (no text content). Cached per result version."""
        from ..library import summarize

        out = []
        for doc_id in storage.list_documents():
            try:
                version = storage.latest_version(doc_id)
                if version is None:
                    continue
                cached = _summary_cache.get(doc_id)
                if cached and cached[0] == version:
                    out.append(cached[1])
                    continue
                res = storage.load_result(doc_id)
            except Exception:
                log.warning("could not read stored result id=%s", doc_id)
                continue
            if res is None:
                continue
            summ = summarize(res)
            _summary_cache[doc_id] = (version, summ)
            out.append(summ)
        return sorted(out, key=lambda d: d["created_at"], reverse=True)

    @app.get("/documents")
    def list_documents():
        return _summaries()

    @app.get("/stats")
    def library_stats():
        """Dashboard numbers: totals, review workload, quality and 14-day activity."""
        from ..library import stats

        return stats(_summaries())

    @app.get("/search")
    def search_documents(q: str, limit: int = 50):
        """Find documents by file name or by words in their recognised text."""
        from ..library import search

        q = q.strip()[:200]
        if not q:
            return {"query": q, "results": []}

        def results():
            for doc_id in storage.list_documents():
                try:
                    r = storage.load_result(doc_id)
                except Exception:
                    continue
                if r is not None:
                    yield r

        return {"query": q, "results": search(results(), q, limit=max(1, min(limit, 200)))}

    from .vault_routes import register as register_vault_routes

    register_vault_routes(app, vault, _doc, _summaries)

    @app.delete("/documents")
    def purge(confirm: bool = False):
        if not confirm:
            raise HTTPException(400, "pass confirm=true to delete all stored documents")
        return {"deleted": storage.purge_all()}

    return app


app = None  # created by `uvicorn ocr_service.api.app:create_app --factory`
