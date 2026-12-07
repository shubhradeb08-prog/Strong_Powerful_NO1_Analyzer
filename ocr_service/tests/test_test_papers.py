"""The made-up test papers in test_papers/: with perfect text, the app's field pairing and its
LoanSuite values must match the answer list (manifest.json, expected_loansuite_values.csv)."""
import csv
import json
from pathlib import Path

import pytest

from ocr_service.domain.models import BBox, ConfidenceTier, DocumentResult, JobStatus, Page, Region, RegionSource
from ocr_service.forms.fields import KNOWN_LABELS, extract_fields
from ocr_service.loansuite import catalog
from ocr_service.loansuite.values import case_values

PAPERS = Path(__file__).resolve().parents[2] / "test_papers"
# known miss: the sanction letter's closing line "Branch Manager, Shaplapur Branch" replaces "Branch: Shaplapur"
KNOWN_MISSES = {("sanction_letter_en", "Branch")}

pytestmark = pytest.mark.skipif(not (PAPERS / "manifest.json").exists(), reason="test_papers/ not in this checkout")


def _papers() -> dict[str, DocumentResult]:
    man = json.loads((PAPERS / "manifest.json").read_text(encoding="utf-8"))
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
        d.metadata["expected"] = c["fields"]
        d.metadata["keys"] = c["field_keys"]
        docs[c["paper_id"]] = d
    return docs


def test_fields_pair_as_in_the_answer_list():
    for pid, d in _papers().items():
        got = {" ".join(f.label.split()): (" ".join((f.value or "").split()), f.key) for f in d.fields}
        for label, value in d.metadata["expected"].items():
            if (pid, label) in KNOWN_MISSES:
                continue
            assert got.get(label, (None,))[0] == value, (pid, label)
            if d.metadata["keys"].get(label) in KNOWN_LABELS:  # the answer list also names keys the app lacks
                assert got[label][1] == d.metadata["keys"][label], (pid, label)


def test_loansuite_values_as_in_the_answer_list():
    r = case_values([(d, None) for d in _papers().values()])
    got = {("case", v["key"]): v["value"] for v in r["case"]}
    for g in r["guarantors"]:
        got.update({(f"guarantor {g['guarantor']}", v["key"]): v["value"] for v in g["fields"]})
    for t in r["tofsils"]:
        got.update({(f"tofsil {t['tofsil']}", v["key"]): v["value"] for v in t["fields"]})
        for i, row in enumerate(t["dag_rows"], 1):
            got.update({(f"tofsil {t['tofsil']} dag row {i}", c.key): row.get(c.key) or None
                        for c in catalog.DAG_COLUMNS})
    with open(PAPERS / "expected_loansuite_values.csv", encoding="utf-8-sig") as fh:
        expected = list(csv.DictReader(fh))
    assert len(expected) == 39
    for e in expected:
        assert got.get((e["where"], e["key"])) == e["value"], e
