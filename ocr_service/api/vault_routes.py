"""Documents vault: categories with guidance, entries, suggestions, due dates and the Excel index."""
from __future__ import annotations

from datetime import date
from typing import Callable, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from ..domain.models import DocumentResult
from ..vault.index import counts, find, index_workbook
from ..vault.store import EntryIn, SubcategoryIn, VaultError, VaultStore
from ..vault.suggest import document_text, suggest

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def register(app: FastAPI, vault: VaultStore, load_doc: Callable[[str], DocumentResult],
             summaries: Callable[[], list[dict]]) -> None:
    def _err(e: VaultError) -> HTTPException:
        return HTTPException(404 if "not found" in str(e) else 400, str(e))

    def _public(c: dict) -> dict:
        return {**c, "subcategories": [{k: v for k, v in s.items() if k not in ("keywords", "fields")}
                                       for s in c["subcategories"]]}

    def _files() -> dict[str, str]:
        return {s["document_id"]: s["filename"] for s in summaries()}

    def _with_doc(e: dict, files: dict[str, str]) -> dict:
        d = e.get("document_id")
        return {**e, "document_filename": files.get(d) if d else None, "document_missing": bool(d) and d not in files,
                "files": vault.files(e["id"])}

    def _check_doc(body: EntryIn) -> None:
        if body.document_id:
            load_doc(body.document_id)  # 404 when the document is gone

    @app.get("/vault/categories")
    def categories():
        """Categories and subcategories with key topics, how and when to use, and entry counts."""
        entries = vault.entries()
        c = counts(entries, date.today())
        filed = {e["document_id"] for e in entries if e.get("document_id")}
        docs = [s for s in summaries() if s["status"] == "completed"]
        cats = []
        for cat in vault.categories():
            pc = _public(cat)
            pc["count"] = c["by_category"].get(cat["id"], 0)
            for s in pc["subcategories"]:
                s["count"] = c["by_subcategory"].get(f"{cat['id']}/{s['id']}", 0)
            cats.append(pc)
        return {"categories": cats, "entries": c["entries"], "expired": c["expired"], "due_soon": c["due_soon"],
                "unfiled_documents": sum(1 for d in docs if d["document_id"] not in filed)}

    @app.post("/vault/categories", status_code=201)
    def add_subcategory(body: SubcategoryIn):
        try:
            return vault.add_subcategory(body)
        except VaultError as e:
            raise _err(e)

    @app.delete("/vault/categories/{category}/{subcategory}")
    def delete_subcategory(category: str, subcategory: str):
        try:
            vault.delete_subcategory(category, subcategory)
        except VaultError as e:
            raise _err(e)
        return {"ok": True}

    @app.get("/vault/entries")
    def list_entries(category: Optional[str] = None, subcategory: Optional[str] = None, tag: Optional[str] = None,
                     q: Optional[str] = None, due: Optional[str] = None):
        """Filter by category, subcategory, tag; `q` searches the entry and its document's text;
        `due=soon` lists papers that expired or expire within 30 days."""
        cache: dict[str, Optional[str]] = {}

        def doc_text(doc_id: str) -> Optional[str]:
            if doc_id not in cache:
                try:
                    cache[doc_id] = document_text(load_doc(doc_id))
                except HTTPException:
                    cache[doc_id] = None
            return cache[doc_id]

        found = find(vault.entries(), date.today(), category=category, subcategory=subcategory, tag=tag,
                     q=(q or "")[:200], due=due, doc_text=doc_text)
        files = _files()
        return {"entries": [_with_doc(e, files) for e in found]}

    @app.post("/vault/entries", status_code=201)
    def create_entry(body: EntryIn):
        _check_doc(body)
        try:
            return _with_doc(vault.create(body), _files())
        except VaultError as e:
            raise _err(e)

    @app.get("/vault/entries/{entry_id}")
    def get_entry(entry_id: str):
        try:
            return _with_doc(vault.get(entry_id), _files())
        except VaultError as e:
            raise _err(e)

    @app.put("/vault/entries/{entry_id}")
    def update_entry(entry_id: str, body: EntryIn):
        """Saves a new version; earlier versions stay in the history."""
        _check_doc(body)
        try:
            return _with_doc(vault.update(entry_id, body), _files())
        except VaultError as e:
            raise _err(e)

    @app.get("/vault/entries/{entry_id}/history")
    def entry_history(entry_id: str):
        try:
            return {"versions": vault.history(entry_id)}
        except VaultError as e:
            raise _err(e)

    @app.delete("/vault/entries/{entry_id}")
    def delete_entry(entry_id: str):
        """Removes the vault entry only; the document itself stays."""
        try:
            vault.delete(entry_id)
        except VaultError as e:
            raise _err(e)
        return {"ok": True}

    @app.post("/vault/entries/{entry_id}/files", status_code=201)
    async def add_file(entry_id: str, file: UploadFile = File(...)):
        """Keeps a file (a filled bank format, a loan check workbook, a letter) with the entry.
        An existing file of the same name is never replaced."""
        data = await file.read(vault.MAX_FILE + 1)
        try:
            return vault.add_file(entry_id, file.filename or "file", data)
        except VaultError as e:
            raise _err(e)

    @app.get("/vault/entries/{entry_id}/files")
    def list_files(entry_id: str):
        try:
            vault.get(entry_id)
        except VaultError as e:
            raise _err(e)
        return {"files": vault.files(entry_id)}

    @app.get("/vault/entries/{entry_id}/files/{name}")
    def get_file(entry_id: str, name: str):
        try:
            p = vault.file_path(entry_id, name)
        except VaultError as e:
            raise _err(e)
        return FileResponse(p, filename=p.name)

    @app.get("/vault/suggest/{document_id}")
    def suggest_for(document_id: str):
        """Where this document probably belongs, the words that led there, and a draft entry."""
        return suggest(load_doc(document_id), vault.categories())

    @app.get("/vault/unfiled")
    def unfiled(limit: int = 100):
        """Analysed documents not in the vault yet, each with a suggestion to accept or change."""
        filed = {e["document_id"] for e in vault.entries() if e.get("document_id")}
        cats = vault.categories()
        out = []
        for s in summaries():
            if s["status"] != "completed" or s["document_id"] in filed:
                continue
            try:
                out.append(suggest(load_doc(s["document_id"]), cats))
            except HTTPException:
                continue
            if len(out) >= max(1, min(limit, 500)):
                break
        return {"documents": out}

    @app.get("/vault/index.xlsx")
    def index_xlsx():
        data = index_workbook(vault.entries(), vault.categories(), _files(), date.today())
        return Response(data, media_type=XLSX_MIME)
