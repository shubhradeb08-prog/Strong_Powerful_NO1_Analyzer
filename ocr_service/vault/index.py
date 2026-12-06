"""Finding vault entries (filters, full-text search, due dates) and the Excel index."""
from __future__ import annotations

import io
import unicodedata
from datetime import date, timedelta
from typing import Callable, Optional

DUE_SOON_DAYS = 30


def _norm(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", s or "").casefold().split())


def due_state(entry: dict, today: date) -> Optional[str]:
    v = entry.get("valid_until")
    if not v:
        return None
    try:
        d = date.fromisoformat(v)
    except ValueError:
        return None
    if d < today:
        return "expired"
    if d <= today + timedelta(days=DUE_SOON_DAYS):
        return "due_soon"
    return None


def entry_text(e: dict) -> str:
    return _norm(" ".join([e.get("title", ""), " ".join(e.get("topics", [])), e.get("how_to_use", ""),
                           e.get("when_to_use", ""), e.get("notes", ""), " ".join(e.get("tags", []))]))


def find(entries: list[dict], today: date, category: Optional[str] = None, subcategory: Optional[str] = None,
         tag: Optional[str] = None, q: Optional[str] = None, due: Optional[str] = None,
         doc_text: Optional[Callable[[str], Optional[str]]] = None) -> list[dict]:
    """Entries matching every filter. `q` searches the entry and the linked document's text;
    `due` is "soon" (expired or due within 30 days)."""
    terms = _norm(q or "").split()
    out = []
    for e in entries:
        if category and e["category"] != category:
            continue
        if subcategory and e["subcategory"] != subcategory:
            continue
        if tag and _norm(tag) not in {_norm(t) for t in e.get("tags", [])}:
            continue
        state = due_state(e, today)
        if due == "soon" and state is None:
            continue
        match_in = None
        if terms:
            own = entry_text(e)
            if all(t in own for t in terms):
                match_in = "entry"
            elif e.get("document_id") and doc_text:
                dt = doc_text(e["document_id"]) or ""
                if all(t in own or t in dt for t in terms):
                    match_in = "document"
            if match_in is None:
                continue
        out.append({**e, "due": state, "match_in": match_in})
    if due == "soon":
        out.sort(key=lambda e: e["valid_until"])
    return out


def counts(entries: list[dict], today: date) -> dict:
    by_cat: dict[str, int] = {}
    by_sub: dict[str, int] = {}
    for e in entries:
        by_cat[e["category"]] = by_cat.get(e["category"], 0) + 1
        k = f"{e['category']}/{e['subcategory']}"
        by_sub[k] = by_sub.get(k, 0) + 1
    states = [due_state(e, today) for e in entries]
    return {"entries": len(entries), "by_category": by_cat, "by_subcategory": by_sub,
            "expired": states.count("expired"), "due_soon": states.count("due_soon")}


def index_workbook(entries: list[dict], categories: list[dict], filenames: dict[str, str], today: date) -> bytes:
    """Excel index of the vault: one row per entry, grouped by category, plus the guidance sheet."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="1F3A8A")
    fills = {"expired": PatternFill("solid", fgColor="FFD6D6"), "due_soon": PatternFill("solid", fgColor="FFF4CC")}
    names = {(c["id"], s["id"]): (c["name"], s["name"]) for c in categories for s in c["subcategories"]}
    order = {k: i for i, k in enumerate(names)}

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Vault"
    ws.append(["Category", "Subcategory", "Title", "Key topics", "How to use", "When to use", "Valid until",
               "Status", "Document", "Tags", "Notes", "Updated"])
    rows = sorted(entries, key=lambda e: (order.get((e["category"], e["subcategory"]), 1 << 20), e["title"].casefold()))
    for e in rows:
        cat, sub = names.get((e["category"], e["subcategory"]), (e["category"], e["subcategory"]))
        state = due_state(e, today)
        doc = filenames.get(e.get("document_id") or "", "(document deleted)" if e.get("document_id") else "")
        ws.append([cat, sub, e["title"], "; ".join(e.get("topics", [])), e.get("how_to_use", ""),
                   e.get("when_to_use", ""), e.get("valid_until") or "",
                   {"expired": "Expired", "due_soon": "Due soon"}.get(state or "", ""), doc,
                   ", ".join(e.get("tags", [])), e.get("notes", ""), (e.get("updated_at") or "")[:10]])
        if state:
            for cell in ws[ws.max_row]:
                cell.fill = fills[state]

    guide = wb.create_sheet("Guidance")
    guide.append(["Category", "Subcategory", "Key topics", "How to use", "When to use"])
    for c in categories:
        for s in c["subcategories"]:
            guide.append([c["name"], s["name"], "; ".join(s.get("topics", [])), s.get("how", ""), s.get("when", "")])

    for sheet, widths in ((ws, [22, 26, 34, 40, 50, 40, 12, 10, 30, 20, 40, 12]), (guide, [22, 30, 45, 60, 50])):
        for cell in sheet[1]:
            cell.font, cell.fill = head_font, head_fill
        for i, w in enumerate(widths):
            sheet.column_dimensions[chr(65 + i)].width = w
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
