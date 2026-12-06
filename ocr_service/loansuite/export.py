"""Workbooks for LoanSuite: the values read for a case, and the field list.

LoanSuite's own Excel import changes forms and fields only, not a case's values, so the values
workbook is for the officer to type from (or to check LoanSuite's Papers screen against).
Its dag sheet has LoanSuite's land schedule columns in LoanSuite's order.
"""
from __future__ import annotations

import io
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import catalog

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_STATUS_BN = {"ok": "ঠিক আছে", "check": "মিলিয়ে দেখুন", "conflict": "কাগজে আলাদা", "missing": "পাওয়া যায়নি",
              "type": "হাতে লিখুন", "computed": "LoanSuite নিজে হিসাব করে"}
_FILL = {"ok": "E2F0D9", "check": "FFF2CC", "conflict": "F8CBAD", "missing": "EDEDED", "type": "DDEBF7",
         "computed": "E2F0D9"}
_SCOPE_BN = {"case": "কেস", "guarantor": "জামিনদার", "tofsil": "তফসিল", "dag": "দাগ"}
_SOURCE_BN = {"paper": "কাগজ থেকে", "typed": "হাতে লিখতে হয়", "computed": "LoanSuite হিসাব করে"}
_STATUS_KEY_BN = {"documented": "ম্যানুয়ালে আছে", "suggested": "প্রস্তাবিত (আপনার তালিকায় মিলিয়ে নিন)",
                  "screen": "তফসিল স্ক্রিনের ঘর", "theirs": "আপনার তালিকা থেকে"}


def _sheet(wb: Workbook, title: str, header: list[str], rows: list[list], widths: list[int]):
    ws = wb.create_sheet(title)
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="D9D9D9")
    for r in rows:
        ws.append(["" if v is None else v for v in r])
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    return ws


def _src(v: dict) -> str:
    return "; ".join(f'{s["filename"]} পৃ.{s["page"]} "{s["label_as_read"]}"' for s in v.get("from", [])[:3])


def values_workbook(result: dict, fields_from: str = "") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "নির্দেশনা"
    lines = [
        "LoanSuite-এর জন্য কাগজ থেকে পড়া মান",
        "কোন ঘরে কী বসবে তা \"কী\" কলামে আছে। মানগুলো LoanSuite যেভাবে চায় সেভাবে লেখা: টাকা শুধু অঙ্কে "
        "(যেমন 350000), তারিখ dd.mm.yyyy (যেমন 13.11.2026), জমি একরে (যেমন 0.4100)।",
        "\"নিশ্চিত %\" ৮০-র নিচে হলে বা \"অবস্থা\" মিলিয়ে দেখুন / কাগজে আলাদা হলে আসল কাগজ দেখে নিন।",
        "\"দাগ\" পাতায় LoanSuite-এর জমির তফসিলের কলাম একই ক্রমে আছে।",
        "\"হাতে লিখুন\" পাতার ঘরগুলো কাগজে পাওয়া যায়নি বা কর্মকর্তাকে লিখতে হয়।",
        "LoanSuite-এর Excel আমদানি শুধু ফর্ম ও ঘর বদলায়, কেসের মান নয়; তাই এই মানগুলো কেসে টাইপ করুন।",
    ]
    if fields_from:
        lines.append(f"ঘরের তালিকা: {fields_from}")
    for ln in lines:
        ws.append([ln])
    ws["A1"].font = Font(bold=True, size=13)
    ws.column_dimensions["A"].width = 110

    rows = []
    groups = [("কেস", None, result["case"])]
    groups += [(f"জামিনদার {g['guarantor']}", g["guarantor"], g["fields"]) for g in result["guarantors"]]
    groups += [(f"তফসিল {t['tofsil']}", t["tofsil"], t["fields"]) for t in result["tofsils"]]
    for name, _, vals in groups:
        for v in vals:
            if v["status"] == "type":
                continue
            rows.append([name, v["key"], v["bn"], v["value"], v["sure"] or None, _STATUS_BN.get(v["status"], v["status"]),
                         _src(v), v["note"]])
    vs = _sheet(wb, "ঘরের মান", ["কোথায়", "কী", "ঘরের নাম", "মান", "নিশ্চিত %", "অবস্থা", "কোথা থেকে", "নোট"],
                rows, [12, 26, 30, 34, 10, 16, 40, 60])
    status_by_text = {b: a for a, b in _STATUS_BN.items()}
    for row in vs.iter_rows(min_row=2):
        st = status_by_text.get(row[5].value)
        if st:
            row[5].fill = PatternFill("solid", fgColor=_FILL[st])

    cols = catalog.DAG_COLUMNS
    drows = []
    for t in result["tofsils"]:
        for r in t["dag_rows"]:
            drows.append([t["tofsil"]] + [r.get(c.key, "") for c in cols] + [", ".join(r.get("from", [])), r.get("note", "")])
        for n in t.get("notes", []):
            drows.append([t["tofsil"]] + [""] * len(cols) + ["", n])
    _sheet(wb, "দাগ", ["তফসিল"] + [c.bn for c in cols] + ["কোথা থেকে", "নোট"], drows,
           [8] + [16] * len(cols) + [30, 50])

    trows = [[{"case": "কেস", "guarantor": f"জামিনদার {t['index']}", "tofsil": f"তফসিল {t['index']}"}.get(
        t["scope"], t["scope"]), t["key"], t["bn"], t["kind"], catalog.TYPING.get(t["kind"], ""), t["note"]]
        for t in result["to_type"]]
    _sheet(wb, "হাতে লিখুন", ["কোথায়", "কী", "ঘরের নাম", "মানের ধরন", "যেভাবে টাইপ করবেন", "কেন"], trows,
           [12, 26, 30, 14, 30, 50])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def field_list_rows(profile: Optional[dict] = None) -> list[dict]:
    """One row per field: what LoanSuite calls it and where the analyzer gets it."""
    if profile:
        out = []
        for f in profile.get("fields", []):
            base = catalog.get(f.get("catalog_key") or "")
            out.append({"key": f["key"], "bn": f.get("bn") or (base.bn if base else ""), "en": f.get("en", ""),
                        "kind": f.get("kind", ""), "group": f.get("group", ""), "scope": f.get("scope", ""),
                        "source": f.get("source", ""), "reads": ", ".join(f.get("reads") or []),
                        "papers": base.papers if base else "", "key_status": "theirs",
                        "used": f.get("used"), "forms": ", ".join(f.get("forms") or []),
                        "matched": f.get("match"), "catalog_key": f.get("catalog_key") or ""})
        return out
    return [{"key": f.key, "bn": f.bn, "en": f.en, "kind": f.kind, "group": f.group, "scope": f.scope,
             "source": f.source, "reads": ", ".join(f.reads) + (f" (+ {f.combine[0]}, {f.combine[1]})" if f.combine
                                                               else ""),
             "papers": f.papers, "key_status": f.status, "used": None, "forms": "", "matched": "",
             "catalog_key": f.key} for f in catalog.FIELDS]


def field_list_workbook(profile: Optional[dict] = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "নির্দেশনা"
    for ln in ["LoanSuite-এর ঘর এবং বিশ্লেষক কোন কাগজ থেকে কোনটি পড়ে",
               "\"কী\" ম্যানুয়ালে আছে এমনগুলো নিশ্চিত। প্রস্তাবিত কী আপনার LoanSuite-এর ঘর তালিকায় অন্য নামে থাকতে পারে: "
               "LoanSuite-এর Excel স্ক্রিন থেকে \"ফর্ম ও ঘর\" রপ্তানি করে বিশ্লেষকে দিলে আসল কী বসে যায়।",
               "\"বিশ্লেষক যা পড়ে\" = কাগজে বিশ্লেষক যে ঘর চেনে।"]:
        ws.append([ln])
    ws["A1"].font = Font(bold=True, size=13)
    ws.column_dimensions["A"].width = 110
    rows = [[r["key"], r["bn"], r["en"], r["kind"], r["group"], _SCOPE_BN.get(r["scope"], r["scope"]),
             _SOURCE_BN.get(r["source"], r["source"]), r["papers"], r["reads"],
             _STATUS_KEY_BN.get(r["key_status"], r["key_status"]), r["forms"]] for r in field_list_rows(profile)]
    _sheet(wb, "ঘর", ["কী", "বাংলা নাম", "ইংরেজি নাম", "মানের ধরন", "দল", "কতবার", "কোথা থেকে", "কোন কাগজে",
                      "বিশ্লেষক যা পড়ে", "কী-এর অবস্থা", "কোন ফর্মে"], rows,
           [26, 32, 26, 12, 12, 10, 16, 30, 30, 26, 30])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
