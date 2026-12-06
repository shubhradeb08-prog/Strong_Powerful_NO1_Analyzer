"""Fill a bank's own Word (.docx) or Excel (.xlsx) format with values read from documents.

Two ways a format can ask for a value:
1. Placeholders: {{name}}, {{nid}}, {{loan_amount}}, {{amount_in_words_bn}}, or a label
   such as {{Father's Name}} / {{পিতা}}.
2. Labels the bank already printed: "Name: ________" in a paragraph, or a table / sheet
   cell "Name" with an empty cell next to it.

Only empty spots are filled; nothing the format already contains is replaced. The
uploaded format is never changed: a new file is returned with a report of every
spot that was filled and every placeholder that had no value.
"""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Callable, Optional

from ..forms.fields import KNOWN_LABELS, _norm_label, match_label
from ..text.bijoy import bijoy_to_unicode, is_bijoy_font, unicode_to_bijoy

PLACEHOLDER = re.compile(r"\{\{\s*([^{}]{1,60}?)\s*\}\}")
_BLANK = re.compile(r"[_.…]{3,}")
_LABEL_THEN_BLANK = re.compile(r"([^\s:：_.…][^:：_…]{0,50}?)\s*[:：]\s*([_.…]{3,})")
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
EXTRA_KEYS = {"amount_in_words_en": "Amount in words (English)", "amount_in_words_bn": "Amount in words (Bengali)",
              "today": "Today's date (DD/MM/YYYY)"}


class FillError(ValueError):
    pass


@dataclass
class FillReport:
    filled: list[dict] = field(default_factory=list)
    no_value: list[dict] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"filled": self.filled, "no_value": self.no_value, "unknown_placeholders": sorted(set(self.unknown)),
                "warnings": self.warnings}


class Resolver:
    """Maps a placeholder or printed label to a value key."""

    def __init__(self, values: dict[str, str]):
        self.values = values
        self._by_label = {_norm_label(k): k for k in values}

    def key_for(self, name: str, strict: bool = False) -> Optional[str]:
        n = name.strip()
        if n in self.values or n in KNOWN_LABELS or n in EXTRA_KEYS:
            return n
        if _norm_label(n) in self._by_label:
            return self._by_label[_norm_label(n)]
        m = match_label(n)
        if m and m[2] >= (0.9 if strict else 0.8):
            return m[0]
        return None

    def label_key(self, text: str) -> Optional[str]:
        """A printed label (possibly with words before it) -> key; strict, since a wrong fill is worse than none."""
        words = text.strip().rstrip(":：").split()
        for k in (4, 3, 2, 1):
            if len(words) >= k:
                key = self.key_for(" ".join(words[-k:]), strict=True)
                if key:
                    return key
        return None


def _value_text(values: dict, key: str) -> Optional[str]:
    v = values.get(key)
    return None if v in (None, "") else str(v)


# ---- Word ----------------------------------------------------------------------------
def _iter_paragraphs(doc):
    def in_tables(tables):
        for t in tables:
            for row in t.rows:
                for cell in row.cells:
                    yield from cell.paragraphs
                    yield from in_tables(cell.tables)
    yield from doc.paragraphs
    yield from in_tables(doc.tables)
    for s in doc.sections:
        for part in (s.header, s.footer):
            yield from part.paragraphs
            yield from in_tables(part.tables)


def _set_paragraph_text(p, new: str) -> None:
    """Replace a paragraph's text, keeping the formatting of its first run."""
    runs = p.runs
    if not runs:
        p.add_run(new)
        return
    runs[0].text = new
    for r in runs[1:]:
        r.text = ""


def _fill_text(text: str, res: Resolver, report: FillReport, where: str, labels: bool) -> str:
    def ph(m):
        name = m.group(1)
        key = res.key_for(name)
        if key is None:
            report.unknown.append(name)
            return m.group(0)
        val = _value_text(res.values, key)
        if val is None:
            report.no_value.append({"where": where, "placeholder": name, "key": key})
            return m.group(0)
        report.filled.append({"where": where, "spot": "{{" + name + "}}", "key": key, "value": val})
        return val

    out = PLACEHOLDER.sub(ph, text)
    if labels:
        def lab(m):
            key = res.label_key(m.group(1))
            val = _value_text(res.values, key) if key else None
            if val is None:
                if key:
                    report.no_value.append({"where": where, "placeholder": m.group(1).strip(), "key": key})
                return m.group(0)
            report.filled.append({"where": where, "spot": m.group(1).strip() + ":", "key": key, "value": val})
            return f"{m.group(1)}: {val}"
        out = _LABEL_THEN_BLANK.sub(lab, out)
    return out


def _run_is_mj(run, para_font: Optional[str], default_font: Optional[str]) -> bool:
    from docx.oxml.ns import qn

    name = run.font.name
    if name is None and run._element.rPr is not None and run._element.rPr.rFonts is not None:
        name = run._element.rPr.rFonts.get(qn("w:ascii")) or run._element.rPr.rFonts.get(qn("w:hAnsi"))
    return is_bijoy_font(name or para_font or default_font)


def _para_mj(p, default_font: Optional[str]) -> bool:
    """Whether the paragraph's text is typed in a SutonnyMJ/Bijoy font (then it holds Bijoy codes)."""
    para_font = p.style.font.name if p.style is not None and p.style.font is not None else None
    runs = [r for r in p.runs if r.text.strip()]
    if not runs:
        return is_bijoy_font(para_font or default_font)
    return all(_run_is_mj(r, para_font, default_font) for r in runs)


_LATIN = re.compile(r"[A-Za-z]")


def _to_mj(text: str, report: FillReport, where: str) -> str:
    if _LATIN.search(text):
        report.warnings.append(f"{where}: English letters were written into a SutonnyMJ (Bijoy) spot, where they show "
                               "as Bengali-looking signs. Change the font of that value to Arial in Word.")
    return unicode_to_bijoy(text)


def fill_docx(data: bytes, values: dict[str, str], labels: bool = True) -> tuple[bytes, FillReport]:
    import docx

    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:
        raise FillError("This Word file could not be opened. Save it as .docx and try again.") from e
    res, report = Resolver(values), FillReport()
    try:
        default_font = d.styles["Normal"].font.name
    except KeyError:
        default_font = None
    mj_spots = 0
    for i, p in enumerate(_iter_paragraphs(d)):
        mj = _para_mj(p, default_font)
        text = bijoy_to_unicode(p.text) if mj else p.text  # read a SutonnyMJ paragraph as real Bengali
        if not text or ("{{" not in text and not (labels and _BLANK.search(text))):
            continue
        where = f"paragraph {i + 1}"
        new = _fill_text(text, res, report, where, labels)
        if new != text:
            # keep run formatting when each placeholder sits inside one run
            run_texts = [bijoy_to_unicode(r.text) if mj else r.text for r in p.runs]
            per_run = [_fill_text(t, res, FillReport(), "", labels) for t in run_texts]
            if mj:
                mj_spots += 1
            if p.runs and "".join(per_run) == new:
                for r, old, t in zip(p.runs, run_texts, per_run):
                    if old != t:
                        r.text = _to_mj(t, report, where) if mj else t
            else:
                _set_paragraph_text(p, _to_mj(new, report, where) if mj else new)
    if labels:
        for ti, t in enumerate(d.tables):
            for ri, row in enumerate(t.rows):
                cells = row.cells
                for ci in range(len(cells) - 1):
                    a, b = cells[ci], cells[ci + 1]
                    if a._tc is b._tc or not a.text.strip() or b.text.strip():
                        continue
                    a_mj = bool(a.paragraphs) and _para_mj(a.paragraphs[0], default_font)
                    key = res.label_key(bijoy_to_unicode(a.text) if a_mj else a.text)
                    val = _value_text(values, key) if key else None
                    if val is None:
                        continue
                    b_mj = _para_mj(b.paragraphs[0], default_font) if b.paragraphs else False
                    where = f"table {ti + 1}, row {ri + 1}"
                    put = _to_mj(val, report, where) if b_mj else val
                    mj_spots += b_mj
                    if b.paragraphs:
                        _set_paragraph_text(b.paragraphs[0], put)
                    else:
                        b.add_paragraph(put)
                    report.filled.append({"where": where, "spot": (bijoy_to_unicode(a.text) if a_mj else a.text).strip(),
                                          "key": key, "value": val})
    if mj_spots:
        report.warnings.append(f"{mj_spots} spot(s) are in SutonnyMJ (Bijoy); their values were written in Bijoy "
                               "so they show correctly in that font.")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue(), report


# ---- Excel ---------------------------------------------------------------------------
_NUMERIC_KEYS = {"loan_amount", "installment", "monthly_income"}


def fill_xlsx(data: bytes, values: dict[str, str], labels: bool = True,
              number: Callable[[str], Optional[float]] | None = None) -> tuple[bytes, FillReport]:
    import openpyxl
    from openpyxl.cell.cell import MergedCell

    try:
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        wb = openpyxl.load_workbook(io.BytesIO(data))
    except Exception as e:
        raise FillError("This Excel file could not be opened. Save it as .xlsx (not .xls) and try again.") from e
    res, report = Resolver(values), FillReport()
    if any(n.startswith(("xl/media/", "xl/drawings/", "xl/charts/")) for n in names):
        report.warnings.append("This Excel format contains pictures or charts (for example a logo). "
                               "They are not kept in the filled copy; add them back or use a Word format.")
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c, MergedCell) or not isinstance(c.value, str):
                    continue
                where = f"{ws.title}!{c.coordinate}"
                mj = is_bijoy_font(c.font.name if c.font is not None else None)
                text = bijoy_to_unicode(c.value) if mj else c.value
                whole = PLACEHOLDER.fullmatch(text.strip())
                if whole:
                    key = res.key_for(whole.group(1))
                    val = _value_text(values, key) if key else None
                    if key in _NUMERIC_KEYS and val and number and (n := number(val)) is not None:
                        c.value = n
                        report.filled.append({"where": where, "spot": text.strip(), "key": key, "value": val})
                        continue
                if "{{" in text:
                    new = _fill_text(text, res, report, where, labels=False)
                    if new != text:
                        c.value = _to_mj(new, report, where) if mj else new
                    continue
                if not labels:
                    continue
                if _BLANK.search(text):
                    new = _fill_text(text, res, report, where, labels=True)
                    if new != text:
                        c.value = _to_mj(new, report, where) if mj else new
                        continue
                key = res.label_key(text)
                if key is None or len(text) > 60:
                    continue
                val = _value_text(values, key)
                if val is None:
                    continue
                for col in range(c.column + 1, min(c.column + 5, ws.max_column + 2)):
                    t = ws.cell(row=c.row, column=col)
                    if isinstance(t, MergedCell):
                        continue
                    if t.value in (None, ""):
                        n = number(val) if (number and key in _NUMERIC_KEYS) else None
                        t_mj = is_bijoy_font(t.font.name if t.font is not None else None)
                        t.value = n if n is not None else (_to_mj(val, report, where) if t_mj else val)
                        report.filled.append({"where": f"{ws.title}!{t.coordinate}", "spot": text.strip(),
                                              "key": key, "value": val})
                    break
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), report


def detect_kind(data: bytes, filename: str) -> str:
    name = filename.lower()
    if name.endswith((".doc", ".xls")):
        raise FillError("Old .doc/.xls files are not supported. Open the format in Word or Excel and "
                        "save it as .docx or .xlsx.")
    try:
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    except zipfile.BadZipFile:
        raise FillError("Choose a Word (.docx) or Excel (.xlsx) format.")
    if "word/document.xml" in names:
        return "docx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    raise FillError("Choose a Word (.docx) or Excel (.xlsx) format.")


def fill_format(data: bytes, filename: str, values: dict[str, str], labels: bool = True) -> tuple[bytes, str, FillReport]:
    from .amount_words import parse_amount

    kind = detect_kind(data, filename)

    def number(v: str) -> Optional[float]:
        a = parse_amount(v)
        return float(a) if a is not None else None

    if kind == "docx":
        out, rep = fill_docx(data, values, labels)
        return out, kind, rep
    out, rep = fill_xlsx(data, values, labels, number)
    return out, kind, rep


# ---- sample formats --------------------------------------------------------------------
def sample_docx() -> bytes:
    import docx

    d = docx.Document()
    d.add_heading("Loan Application (sample format)", 1)
    d.add_paragraph("Placeholders in double braces are replaced. Labels followed by a blank line or an empty "
                    "table cell are filled too. Delete this paragraph in your own format.")
    for line in ["Applicant Name: {{name}}", "আবেদনকারীর নাম: {{name_bn}}", "Father's Name: {{father}}",
                 "Mother's Name: {{mother}}", "NID No: {{nid}}", "Date of Birth: {{date_of_birth}}",
                 "Mobile: ______________", "Address: ______________"]:
        d.add_paragraph(line)
    t = d.add_table(rows=4, cols=2)
    t.style = "Table Grid"
    for i, lab in enumerate(["Loan Amount", "In Words", "Branch", "Date"]):
        t.cell(i, 0).text = lab
    d.add_paragraph("")
    d.add_paragraph("টাকার পরিমাণ (কথায়): {{amount_in_words_bn}}")
    d.add_paragraph("Prepared on {{today}}")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def sample_xlsx() -> bytes:
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Loan form"
    ws["A1"] = "Loan Application (sample format)"
    ws["A1"].font = Font(bold=True, size=14)
    rows = [("Applicant Name", None), ("Father's Name", None), ("Mother's Name", None), ("NID No", None),
            ("Mobile", None), ("Loan Amount", "{{loan_amount}}"), ("In Words", "{{amount_in_words_en}}"),
            ("কথায়", "{{amount_in_words_bn}}"), ("Branch", None), ("Date", "{{today}}")]
    for i, (lab, v) in enumerate(rows, start=3):
        ws.cell(row=i, column=1, value=lab).font = Font(bold=True)
        if v:
            ws.cell(row=i, column=2, value=v)
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 60
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
