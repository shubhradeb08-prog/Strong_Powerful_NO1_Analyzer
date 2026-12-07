"""Feed all six papers' expected lines to the app as one loan case, as if OCR read them perfectly,
and compare the LoanSuite values it gives with expected_loansuite_values.csv.
Needs a copy of the analyzer that has ocr_service/loansuite (branch loansuite-fields)."""
import csv, json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from ocr_service.domain.models import BBox, ConfidenceTier, DocumentResult, JobStatus, Page, Region, RegionSource
from ocr_service.forms.fields import extract_fields
from ocr_service.loansuite import catalog
from ocr_service.loansuite.values import case_values

here = Path(sys.argv[2]).parent
man = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
docs = {}
for c in man["cases"]:
    if c["paper_id"] in docs:
        continue
    regs = [Region(id=f"r{i}", page_index=0, bbox=BBox(x0=0.08, y0=0.05 + i * 0.035, x1=0.9, y1=0.07 + i * 0.035),
                   text=t, confidence=0.99, tier=ConfidenceTier.HIGH, source=RegionSource.PROVIDER)
            for i, t in enumerate(c["lines"])]
    page = Page(index=0, width_px=1240, height_px=1754, regions=regs)
    d = DocumentResult(document_id=c["paper_id"], filename=c["paper_id"], media_type="image/png", size_bytes=1,
                       sha256="0" * 64, original_ref="x", page_count=1, pages=[page], status=JobStatus.COMPLETED)
    d.fields = extract_fields(page)
    docs[c["paper_id"]] = d
r = case_values([(d, None) for d in docs.values()])
got = {}
for v in r["case"]:
    got[("case", v["key"])] = v["value"]
for g in r["guarantors"]:
    for v in g["fields"]:
        got[(f"guarantor {g['guarantor']}", v["key"])] = v["value"]
for t in r["tofsils"]:
    for v in t["fields"]:
        got[(f"tofsil {t['tofsil']}", v["key"])] = v["value"]
    for i, row in enumerate(t["dag_rows"], 1):
        for col in catalog.DAG_COLUMNS:
            got[(f"tofsil {t['tofsil']} dag row {i}", col.key)] = row.get(col.key) or None
exp = list(csv.DictReader(open(here / "expected_loansuite_values.csv", encoding="utf-8-sig")))
ok = sum(got.get((e["where"], e["key"])) == e["value"] for e in exp)
print(f"{ok}/{len(exp)} LoanSuite values as in the answer list")
for e in exp:
    if got.get((e["where"], e["key"])) != e["value"]:
        print("   ", e["where"], e["key"], "expected", repr(e["value"]), "got", repr(got.get((e["where"], e["key"]))))
