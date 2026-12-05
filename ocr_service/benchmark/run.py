"""Benchmark harness.

    python -m ocr_service.benchmark.run --out bench_out [--providers easyocr_local]

Runs every synthetic case through the real pipeline (identical images and
preprocessing for every engine), then reports CER, WER, reading order,
field accuracy, hallucination on blank pages, latency and cost per page.
Results are written as JSON and Markdown. Nothing here invents a number:
every value comes from an actual run.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import threading
import time
from pathlib import Path

from ..config import Settings
from ..domain.models import DocumentResult, ProcessingOptions
from ..pipeline import Pipeline, sha256
from ..providers.registry import build_default_registry
from ..storage import Storage, new_id
from ..validation import validate_upload
from .fixtures import Case, build
from .metrics import cer, order_score, wer

COST_PER_PAGE = {"easyocr_local": 0.0}  # cloud engines: fill from the provider's price list before comparing


def text_lines(res: DocumentResult) -> list[str]:
    out = []
    for p in res.pages:
        for r in sorted(p.regions, key=lambda r: r.reading_order if r.reading_order is not None else 1 << 30):
            if r.text and r.type.value not in ("checkbox", "image"):
                out.append(r.text)
    return out


def run_case(pipe: Pipeline, storage: Storage, case: Case, folder: Path, provider_ids: list[str]) -> dict:
    data = (folder / case.file).read_bytes()
    det = validate_upload(data, pipe.settings)
    doc = DocumentResult(document_id=new_id(), filename=case.file, media_type=det.media_type,
                         size_bytes=len(data), sha256=sha256(data),
                         original_ref="")
    doc.original_ref = storage.write_new(doc.document_id, "original", "original.png", data)
    t0 = time.perf_counter()
    res = pipe.run(doc, data, det, ProcessingOptions(provider_ids=provider_ids, generate_variants=False),
                   lambda *a: None, threading.Event())
    seconds = time.perf_counter() - t0
    lines = text_lines(res)
    hyp, ref = "\n".join(lines), "\n".join(case.lines)
    regions = [r for r in res.all_regions() if r.text and r.type.value not in ("checkbox", "image")]
    row = {
        "case": case.case_id, "degradation": case.degradation, "status": res.status.value,
        "seconds": round(seconds, 2),
        "cer": round(cer(ref, hyp), 4) if case.lines else None,
        "wer": round(wer(ref, hyp), 4) if case.lines else None,
        "order": None if math.isnan(o := order_score(case.lines, lines)) else round(o, 3),
        "regions": len(regions),
        "low_tier_share": round(sum(r.tier.value == "low" for r in regions) / len(regions), 3) if regions else None,
        "hallucinated_chars": len(hyp.replace("\n", "")) if not case.lines else 0,
        "output": lines,
    }
    if case.fields:
        got = {" ".join(f.label.split()): " ".join((f.value or "").split()) for f in res.fields}
        row["fields_expected"] = len(case.fields)
        row["fields_correct"] = sum(got.get(k) == v for k, v in case.fields.items())
        row["fields_found"] = got
        # what a person gets by pressing "Use this spelling" on every suggestion
        sug = {" ".join(f.label.split()): " ".join((f.suggestion.value if f.suggestion else f.value or "").split())
               for f in res.fields}
        row["fields_correct_with_suggestions"] = sum(sug.get(k) == v for k, v in case.fields.items())
        row["suggestions"] = sum(1 for f in res.fields if f.suggestion)
    storage.delete(doc.document_id)
    return row


def summarize(rows: list[dict]) -> dict:
    text_rows = [r for r in rows if r["cer"] is not None]
    by_deg: dict[str, list[float]] = {}
    for r in text_rows:
        by_deg.setdefault(r["degradation"], []).append(r["cer"])
    return {
        "cases": len(rows),
        "mean_cer": round(sum(r["cer"] for r in text_rows) / len(text_rows), 4) if text_rows else None,
        "mean_wer": round(sum(r["wer"] for r in text_rows) / len(text_rows), 4) if text_rows else None,
        "mean_cer_by_degradation": {k: round(sum(v) / len(v), 4) for k, v in sorted(by_deg.items())},
        "mean_seconds_per_page": round(sum(r["seconds"] for r in rows) / len(rows), 2),
        "hallucinated_chars_on_blank": sum(r["hallucinated_chars"] for r in rows),
        "failed_cases": [r["case"] for r in rows if r["status"] not in ("completed",)],
    }


def to_markdown(meta: dict, rows: list[dict], summary: dict) -> str:
    lines = [f"# Benchmark results ({meta['date']})", "",
             f"Engine(s): {', '.join(meta['providers'])}. Machine: {meta['machine']}. "
             f"Cost per page: {meta['cost_per_page']}.", "",
             "Synthetic pages only (generated text in FreeSans), so these numbers describe this test set, "
             "not real-world accuracy.", "",
             "| Case | CER | WER | Order | Low-tier share | Seconds |", "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['case']} | {r['cer']} | {r['wer']} | {r['order']} | {r['low_tier_share']} | {r['seconds']} |")
    lines += ["", "## Summary", "", "```json", json.dumps(summary, ensure_ascii=False, indent=2), "```"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="bench_out")
    ap.add_argument("--providers", default="easyocr_local")
    ap.add_argument("--cases", default="", help="comma-separated case ids to run (default: all)")
    args = ap.parse_args(argv)
    out = Path(args.out)
    fixtures = out / "fixtures"
    cases = build(fixtures)
    if args.cases:
        wanted = set(args.cases.split(","))
        cases = [c for c in cases if c.case_id in wanted]
    settings = Settings(data_dir=out / "data", max_file_bytes=50 << 20, max_pages=50, max_pixels=80_000_000,
                        render_dpi=200)
    storage = Storage(settings.data_dir)
    registry = build_default_registry()
    providers = [p for p in args.providers.split(",") if p]
    pipe = Pipeline(settings, storage, registry)
    rows = [run_case(pipe, storage, c, fixtures, providers) for c in cases]
    summary = summarize(rows)
    meta = {"date": time.strftime("%Y-%m-%d"), "providers": providers,
            "machine": f"{platform.system()} {platform.machine()}, CPU only",
            "cost_per_page": {p: COST_PER_PAGE.get(p, "unknown") for p in providers}}
    (out / "results.json").write_text(json.dumps({"meta": meta, "summary": summary, "rows": rows},
                                                 ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "results.md").write_text(to_markdown(meta, rows, summary), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    main()
