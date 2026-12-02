# Benchmark results (2026-12-02)

Engine(s): easyocr_local. Machine: Linux x86_64, CPU only. Cost per page: {'easyocr_local': 0.0}.

Synthetic pages only (generated text in FreeSans), so these numbers describe this test set, not real-world accuracy.

| Case | CER | WER | Order | Low-tier share | Seconds |
|---|---|---|---|---|---|
| en_clean | 0.0458 | 0.2857 | None | 0.4 | 10.79 |
| en_blur | 0.0131 | 0.0952 | 1.0 | 0.2 | 6.77 |
| en_noise | 0.0065 | 0.0476 | 1.0 | 0.4 | 6.57 |
| en_skew | 0.2092 | 0.1905 | 1.0 | 0.143 | 6.67 |
| en_low_res | 0.0 | 0.0 | 1.0 | 0.2 | 4.72 |
| en_shadow | 0.0 | 0.0 | 1.0 | 0.0 | 6.58 |
| en_jpeg | 0.0915 | 0.5714 | None | 0.8 | 6.46 |
| bn_clean | 0.0 | 0.0 | 1.0 | 0.25 | 5.61 |
| bn_blur | 0.1839 | 0.7143 | None | 0.75 | 5.78 |
| bn_noise | 0.0 | 0.0 | 1.0 | 0.25 | 5.95 |
| bn_skew | 0.0 | 0.0 | 1.0 | 0.0 | 6.33 |
| bn_low_res | 0.069 | 0.2857 | None | 0.25 | 3.62 |
| bn_shadow | 0.0 | 0.0 | 1.0 | 0.0 | 5.55 |
| bn_jpeg | 0.0115 | 0.1429 | 1.0 | 0.5 | 5.71 |
| blank | None | None | None | None | 0.08 |
| form_fields | 0.012 | 0.0909 | 1.0 | 0.25 | 6.07 |

## Summary

```json
{
  "cases": 16,
  "mean_cer": 0.0428,
  "mean_wer": 0.1616,
  "mean_cer_by_degradation": {
    "blur": 0.0985,
    "clean": 0.0193,
    "jpeg": 0.0515,
    "low_res": 0.0345,
    "noise": 0.0032,
    "shadow": 0.0,
    "skew": 0.1046
  },
  "mean_seconds_per_page": 5.83,
  "hallucinated_chars_on_blank": 0,
  "failed_cases": []
}
```

## How to read this

- **CER / WER**: character / word error rate against the exact text the page was generated from (0 = perfect). Bengali is compared by Unicode code points, so a missing vowel sign counts as an error.
- **Order**: share of line pairs that came out in the right order (only lines read exactly can be matched; blank = too few exact lines to measure).
- **Low-tier share**: share of text regions the app flagged LOW for review.
- **Form fields**: 3 of 4 label/value pairs were read exactly on the `form_fields` page.
- **Blank page**: 0 characters produced (no invented text).

## What this shows (on this synthetic set only)

- Clean, noisy and shadowed pages read well in both languages.
- Blur hurts Bengali most (CER 0.18 vs 0.01 for English): vowel signs and conjuncts are lost.
- **Skewed English pages are the weakest case (CER 0.21)**: lines get split and "Loan" becomes "_0an". Today OCR runs on the page as captured so that coordinates stay exact. Next improvement: run OCR on the deskewed variant and map the boxes back.
- Low-quality JPEG mostly breaks capital letters (L, D, N) in English.
- Mean time per page on this cloud CPU: about 6 s, with no graphics card.

## Not measured yet

Handwriting (no handwritten samples), real scanned documents, Gemini (no key), table cells, cost on cloud engines.
Re-run with `python -m ocr_service.benchmark.run --out bench_out` on your own PC; add your own non-sensitive samples to the manifest to measure them the same way.
