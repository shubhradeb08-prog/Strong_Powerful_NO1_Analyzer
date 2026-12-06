"""Feed each paper's expected lines to the app's own field pairing, as if OCR read them perfectly,
and compare with the answer list."""
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from ocr_service.domain.models import BBox, Page, Region, RegionSource, RegionType, ConfidenceTier
from ocr_service.forms.fields import extract_fields

man = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
seen = set()
for c in man["cases"]:
    if c["paper_id"] in seen:
        continue
    seen.add(c["paper_id"])
    regs = []
    n = len(c["lines"])
    for i, t in enumerate(c["lines"]):
        y0 = 0.05 + i * 0.85 / n
        regs.append(Region(id=f"r{i}", page_index=0, type=RegionType.LINE if hasattr(RegionType, "LINE") else list(RegionType)[0],
                           bbox=BBox(x0=0.08, y0=y0, x1=0.9, y1=y0 + 0.02), reading_order=i, text=t, confidence=0.99,
                           tier=ConfidenceTier.HIGH, source=RegionSource.OCR if hasattr(RegionSource, "OCR") else list(RegionSource)[0]))
    page = Page(index=0, width_px=1240, height_px=1754, regions=regs)
    got = {" ".join(f.label.split()): " ".join((f.value or "").split()) for f in extract_fields(page)}
    exp = c["fields"]
    ok = sum(got.get(k) == v for k, v in exp.items())
    print(f"{c['paper_id']}: {ok}/{len(exp)} fields paired as in the answer list")
    for k, v in exp.items():
        if got.get(k) != v:
            print("   expected", repr(k), "=", repr(v), "| got", repr(got.get(k)))
