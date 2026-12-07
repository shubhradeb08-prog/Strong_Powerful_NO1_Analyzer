"""LoanSuite: the fields its forms use, and the values read from a case's papers in its keys."""
from __future__ import annotations

from typing import Callable, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..domain.models import DocumentResult
from ..loansuite.export import XLSX_MIME, field_list_rows, field_list_workbook, values_workbook
from ..loansuite.setup_book import MAX_BOOK_BYTES, ProfileStore, SetupError, profile_fields, read_book
from ..loansuite.values import RoleError, case_values

MAX_DOCS = 60


class CaseDocIn(BaseModel):
    document_id: str
    role: Optional[str] = None  # borrower / guarantor:1 / property:1 / property:1:baya1


class CaseIn(BaseModel):
    documents: list[CaseDocIn] = Field(default_factory=list)
    use_my_fields: bool = True  # only the fields the user's own LoanSuite forms use, when their export was read


def register(app: FastAPI, profiles: ProfileStore, load_doc: Callable[[str], DocumentResult]) -> None:
    def _profile_summary(p: Optional[dict]) -> Optional[dict]:
        if not p:
            return None
        used = [f for f in p["fields"] if f.get("used")]
        return {"source_file": p.get("source_file"), "read_at": p.get("read_at"), "forms": len(p.get("forms", [])),
                "fields": len(p["fields"]), "used": len(used),
                "filled_from_papers": sum(1 for f in used if f.get("source") == "paper"),
                "typed_by_officer": sum(1 for f in used if f.get("source") == "typed")}

    def _values(body: CaseIn) -> tuple[dict, str]:
        docs = list({d.document_id.strip(): d for d in body.documents if d.document_id.strip()}.values())
        if not docs:
            raise HTTPException(400, "choose at least one document")
        if len(docs) > MAX_DOCS:
            raise HTTPException(400, f"at most {MAX_DOCS} documents for one case")
        profile = profiles.get() if body.use_my_fields else None
        try:
            result = case_values([(load_doc(d.document_id), d.role) for d in docs], profile_fields(profile))
        except RoleError as e:
            raise HTTPException(400, str(e))
        result["fields_from"] = "your LoanSuite export" if profile else "the analyzer's LoanSuite field list"
        return result, (f"আপনার LoanSuite রপ্তানি ({profile.get('source_file')})" if profile
                        else "বিশ্লেষকের LoanSuite ঘর তালিকা")

    @app.get("/loansuite/fields")
    def loansuite_fields():
        """The LoanSuite fields the analyzer fills, and which paper gives each."""
        p = profiles.get()
        return {"setup": _profile_summary(p), "fields": field_list_rows(p), "forms": (p or {}).get("forms", [])}

    @app.get("/loansuite/fields.xlsx")
    def loansuite_fields_xlsx():
        return Response(field_list_workbook(profiles.get()), media_type=XLSX_MIME,
                        headers={"Content-Disposition": 'attachment; filename="loansuite_fields.xlsx"'})

    @app.post("/loansuite/setup")
    async def loansuite_setup(file: UploadFile = File(...)):
        """Read LoanSuite's "ফর্ম ও ঘর" Excel export so values follow the user's own fields."""
        data = await file.read(MAX_BOOK_BYTES + 1)
        try:
            profile = read_book(data, file.filename or "")
        except SetupError as e:
            raise HTTPException(400, str(e))
        profiles.save(profile)
        return {"setup": _profile_summary(profile), "fields": field_list_rows(profile)}

    @app.delete("/loansuite/setup")
    def loansuite_setup_clear():
        profiles.clear()
        return {"setup": None}

    @app.post("/loansuite/values")
    def loansuite_values(body: CaseIn):
        """Values for a case in LoanSuite's keys, with how sure each is and where it came from."""
        return _values(body)[0]

    @app.post("/loansuite/values.xlsx")
    def loansuite_values_xlsx(body: CaseIn):
        result, from_ = _values(body)
        return Response(values_workbook(result, from_), media_type=XLSX_MIME,
                        headers={"Content-Disposition": 'attachment; filename="loansuite_values.xlsx"'})
