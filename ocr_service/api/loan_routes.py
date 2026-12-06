"""Loan and bank tools: templates, loan-file check, amount in words, filling bank formats, batch Excel."""
from __future__ import annotations

import base64
from decimal import Decimal, InvalidOperation
from typing import Callable, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..domain.models import DocumentResult
from ..forms.fields import KNOWN_LABELS
from ..loan.amount_words import number_to_words_bn, number_to_words_en, parse_amount, words_to_number
from ..loan.batch import batch_workbook
from ..loan.check import TemplateError, TemplateStore, check_loan_file, merged_values
from ..loan.fill import DOCX_MIME, EXTRA_KEYS, XLSX_MIME, FillError, fill_format, sample_docx, sample_xlsx

MAX_FORMAT_BYTES = 20 << 20
MAX_DOCS = 200


class TemplateFieldIn(BaseModel):
    key: Optional[str] = None
    label: Optional[str] = None
    required: bool = True


class TemplateIn(BaseModel):
    name: str
    description: str = ""
    fields: list[TemplateFieldIn] = Field(default_factory=list)


class DocsIn(BaseModel):
    document_ids: list[str]
    template_id: str = "loan_file"


def register(app: FastAPI, templates: TemplateStore, load_doc: Callable[[str], DocumentResult]) -> None:
    def _docs(ids: list[str]) -> list[DocumentResult]:
        ids = list(dict.fromkeys(i.strip() for i in ids if i and i.strip()))
        if not ids:
            raise HTTPException(400, "choose at least one document")
        if len(ids) > MAX_DOCS:
            raise HTTPException(400, f"at most {MAX_DOCS} documents at a time")
        return [load_doc(i) for i in ids]

    def _template(tid: str) -> dict:
        try:
            return templates.get(tid)
        except TemplateError as e:
            raise HTTPException(404, str(e))

    @app.get("/loan/templates")
    def list_templates():
        """Built-in loan templates and the user's own, plus every field a template can ask for."""
        known = [{"key": k, "label": v[0], "aliases": v[1:]} for k, v in KNOWN_LABELS.items()]
        return {"templates": templates.list(), "known_fields": known, "extra_placeholders": EXTRA_KEYS}

    @app.post("/loan/templates", status_code=201)
    def create_template(t: TemplateIn):
        try:
            return templates.create(t.name, [f.model_dump() for f in t.fields], t.description)
        except TemplateError as e:
            raise HTTPException(400, str(e))

    @app.delete("/loan/templates/{template_id}")
    def delete_template(template_id: str):
        try:
            templates.delete(template_id)
        except TemplateError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.post("/loan/check")
    def loan_check(body: DocsIn):
        """Found / missing / to-check / different values for each template field, and figures-vs-words."""
        return check_loan_file(_docs(body.document_ids), _template(body.template_id))

    @app.get("/loan/words")
    def amount_words(amount: Optional[str] = None, words: Optional[str] = None):
        """Amount -> words in English and Bengali, or words -> amount."""
        if amount:
            a = parse_amount(amount)
            if a is None:
                try:
                    a = Decimal(amount)
                except InvalidOperation:
                    raise HTTPException(400, "not an amount")
            if a < 0 or a >= Decimal(10) ** 15:
                raise HTTPException(400, "amount out of range")
            return {"amount": str(a), "words_en": number_to_words_en(a), "words_bn": number_to_words_bn(a)}
        if words:
            p = words_to_number(words[:500])
            return {"amount": str(p.value) if p.value is not None else None, "problem": p.problem,
                    "read_as": [{"written": a, "understood": b} for a, b in p.read_as]}
        raise HTTPException(400, "give amount or words")

    @app.post("/loan/fill")
    async def fill(file: UploadFile = File(...), document_ids: str = Form(...), template_id: str = Form("loan_file"),
                   fill_labels: bool = Form(True)):
        """Fill the bank's own Word/Excel format. The format is not stored; a new file is returned."""
        data = await file.read(MAX_FORMAT_BYTES + 1)
        if len(data) > MAX_FORMAT_BYTES:
            raise HTTPException(413, "the format file is larger than 20 MB")
        docs = _docs(document_ids.split(","))
        values, warnings = merged_values(docs, _template(template_id))
        try:
            out, kind, report = fill_format(data, file.filename or "format", values, labels=fill_labels)
        except FillError as e:
            raise HTTPException(400, str(e))
        report.warnings[:0] = warnings
        return {"kind": kind, "mime": DOCX_MIME if kind == "docx" else XLSX_MIME,
                "report": report.as_dict(), "file_base64": base64.b64encode(out).decode("ascii")}

    @app.post("/loan/batch.xlsx")
    def batch_excel(body: DocsIn):
        data = batch_workbook(_docs(body.document_ids), _template(body.template_id))
        return Response(data, media_type=XLSX_MIME)

    @app.get("/loan/sample-format/{kind}")
    def sample_format(kind: str):
        if kind == "docx":
            return Response(sample_docx(), media_type=DOCX_MIME)
        if kind == "xlsx":
            return Response(sample_xlsx(), media_type=XLSX_MIME)
        raise HTTPException(400, "kind is docx or xlsx")
