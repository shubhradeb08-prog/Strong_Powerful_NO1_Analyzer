"""FastAPI service. Binds to localhost by default; see README for running."""
from __future__ import annotations

import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, ValidationError as PydanticValidationError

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
from ..pipeline import Pipeline, sha256
from ..providers.registry import ConsentError, ProviderRegistry, build_default_registry, check_upload_consent
from ..storage import Storage, StorageError, new_id, safe_display_name
from ..validation import ValidationError, validate_upload

log = logging.getLogger("analyzer")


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

    app = FastAPI(title="Document Analyzer / Extractor service", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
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
        return res

    @app.get("/health")
    def health():
        return {"status": "ok", "providers_configured": sum(1 for p in registry.describe() if p["configured"])}

    @app.get("/providers")
    def providers():
        return {"providers": registry.describe(),
                "note": "Local providers keep documents on this computer. Cloud providers receive data only "
                        "when a request sets allow_cloud_upload=true and names them."}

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
        storage.save_result(res)  # new version; earlier versions are kept
        return {"ok": True, "corrections": len(res.corrections)}

    @app.get("/documents/{document_id}/export/{fmt}")
    def export(document_id: str, fmt: str):
        res = _doc(document_id)
        if fmt == "json":
            return Response(to_json(res), media_type="application/json")
        if fmt == "txt":
            return PlainTextResponse(to_txt(res))
        if fmt == "csv":
            return Response(to_csv(res), media_type="text/csv")
        if fmt == "docx":
            return Response(to_docx(res), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        if fmt == "pdf":
            try:
                data, warns = to_searchable_pdf(res, storage)
            except ExportError as e:
                raise HTTPException(400, str(e))
            return Response(data, media_type="application/pdf",
                            headers={"X-Export-Warnings": " | ".join(warns).encode("ascii", "replace").decode()})
        raise HTTPException(400, "supported formats: json, txt, csv, docx, pdf")

    @app.get("/documents/{document_id}/pages/{page_index}/image")
    def page_image(document_id: str, page_index: int):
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
        return FileResponse(path, media_type="image/png")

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
            metadata={"reprocessed_from_version": True},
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

    @app.get("/documents")
    def list_documents():
        """Summaries of stored documents, newest first (no text content)."""
        out = []
        for doc_id in storage.list_documents():
            try:
                res = storage.load_result(doc_id)
            except Exception:
                res = None
            if res is None:
                continue
            out.append({"document_id": doc_id, "filename": res.filename, "status": res.status.value,
                        "page_count": res.page_count, "created_at": res.created_at.isoformat()})
        return sorted(out, key=lambda d: d["created_at"], reverse=True)

    @app.delete("/documents")
    def purge(confirm: bool = False):
        if not confirm:
            raise HTTPException(400, "pass confirm=true to delete all stored documents")
        return {"deleted": storage.purge_all()}

    return app


app = None  # created by `uvicorn ocr_service.api.app:create_app --factory`
