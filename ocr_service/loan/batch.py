"""One Excel workbook for many documents: a row per document with the template's fields,
a sheet of everything to check, and the amount-in-words results."""
from __future__ import annotations

import io

from ..domain.models import DocumentResult
from .check import amount_checks, check_loan_file


def batch_workbook(docs: list[DocumentResult], template: dict) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="1F3A8A")
    fills = {"check": PatternFill("solid", fgColor="FFF4CC"), "conflict": PatternFill("solid", fgColor="FFE0CC"),
             "missing": PatternFill("solid", fgColor="FFD6D6"), "mismatch": PatternFill("solid", fgColor="FFD6D6"),
             "unreadable": PatternFill("solid", fgColor="FFF4CC")}

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Documents"
    fields = template["fields"]
    header = ["File", "Status", "Pages", "Ready"] + [f["label"] for f in fields] + ["To check"]
    ws.append(header)
    issues = wb.create_sheet("To check")
    issues.append(["File", "Field", "Problem", "Value", "Page"])
    amounts = wb.create_sheet("Amount in words")
    amounts.append(["File", "Page", "Words", "Words = amount", "Figures", "Result", "Note"])

    for d in docs:
        res = check_loan_file([d], template)
        by_key = {r["key"]: r for r in res["rows"]}
        problems = [r for r in res["rows"] if r["status"] in ("check", "conflict", "missing")]
        row = [d.filename, d.status.value, d.page_count, "yes" if res["ready"] else "no"]
        row += [by_key[f["key"]]["value"] or "" for f in fields]
        row.append(len(problems) + sum(c["status"] in ("mismatch", "unreadable") for c in res["amount_checks"]))
        ws.append(row)
        r_idx = ws.max_row
        for i, f in enumerate(fields):
            st = by_key[f["key"]]["status"]
            if st in fills:
                ws.cell(row=r_idx, column=5 + i).fill = fills[st]
        for p in problems:
            src = p["source"] or {}
            issues.append([d.filename, p["label"], p["note"], p["value"] or "",
                           (src.get("page_index", -1) + 1) if src else ""])
            issues.cell(row=issues.max_row, column=3).fill = fills[p["status"]]
        for c in amount_checks(d):
            amounts.append([d.filename, c["page_index"] + 1, c["words"], c["words_amount"] or "",
                            (c["figure"] or {}).get("value", ""), c["status"], c["note"]])
            if c["status"] in fills:
                amounts.cell(row=amounts.max_row, column=6).fill = fills[c["status"]]

    for sheet in (ws, issues, amounts):
        for cell in sheet[1]:
            cell.font, cell.fill = head_font, head_fill
            cell.alignment = Alignment(vertical="center")
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for col in range(1, sheet.max_column + 1):
            longest = max((len(str(c.value)) for c in sheet[get_column_letter(col)] if c.value is not None), default=8)
            sheet.column_dimensions[get_column_letter(col)].width = min(60, max(10, longest + 2))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
