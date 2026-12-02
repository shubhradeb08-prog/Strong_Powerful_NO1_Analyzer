# Stage 5 report (2026-12-02): text recognition

## Decision in effect
Azure needed a payment card, so Deva chose: **EasyOCR on the local machine first,
Google Gemini optional** for unclear regions. Tesseract is not used (spec).
Azure (or another provider) can be added later as another adapter.

## Files changed
- `ocr_service/providers/easyocr_provider.py` local engine adapter (bn+en)
- `ocr_service/providers/gemini_provider.py` cloud adapter, REST via the standard library
- `ocr_service/providers/routing.py` routing, fallback conditions, engine comparison, unusual-content flags
- `ocr_service/providers/registry.py` local vs cloud consent, default registry
- `ocr_service/pipeline.py`, `ocr_service/api/app.py`, `ocr_service/domain/models.py` wiring
- `ocr_service/domain/reading_order.py` fix: full-page image regions and line-level boxes
- `ocr_service/requirements-ocr.txt`, `.env.example`, README
- tests: `test_ocr.py` (new), `test_domain.py`, `test_api.py`

## Routing rules
1. Text PDFs and DOCX are not OCR'd.
2. EasyOCR reads every other non-blank page, at the rendered page's own
   geometry (only uniform upscaling), so coordinates stay exact.
3. Gemini is called only with per-document consent, only for regions that are
   LOW tier or unread, worst first, up to the cap. Rate-limit or auth errors
   stop further calls.
4. Agreement raises a LOW region to MEDIUM (never HIGH). Disagreement keeps the
   local text, stores both candidates, and flags `provider_disagreement`.
5. EasyOCR output is never marked handwriting-verified. Gemini output is
   capped at MEDIUM and has no numeric confidence.

## Tests run and results
`python -m pytest` (Linux, Python 3.13, EasyOCR models installed): **75 passed, 0 failed**.
In CI the real-engine test is skipped (models are not installed there).

Real EasyOCR run on one synthetic image (FreeSans font, 48 px), not a benchmark:
| Line | EasyOCR output | Confidence | Tier |
|---|---|---|---|
| `Loan amount 125000 Taka` | `Loan amount 125000 Taka` (exact) | 0.664 | medium |
| `আমার সোনার বাংলা` | `আমার সনার বাংলা` (missed the vowel sign in সোনার) | 0.491 | low |

The Bengali miss was correctly put in the LOW tier, which is the routing rule that sends it to review or to Gemini.
An end-to-end run on a synthetic two-column scanned PDF read all 37 lines and,
after the reading-order fix, returned them title, left column, right column.
That run took about 21 s on this container's CPU.

Gemini: unit-tested with recorded-shape responses (success, unreadable,
disagreement, malformed JSON, partial response, 401/429/5xx, timeout).
**Not tested against the live API**: no key was available here.

## Known limitations
- No accuracy claims. Bengali print can lose vowel signs; handwriting is not supported by EasyOCR.
- EasyOCR + PyTorch is a large install (CPU build recommended; models a few hundred MB).
- Printed vs handwritten classification only comes from Gemini, and is marked low confidence.
- Confidence thresholds for EasyOCR (0.85 / 0.55) are provisional until Stage 10.
- Form fields, OCR tables, DOCX and searchable-PDF exports are still to come.

## Next stage
Stage 6: Flutter UI (Windows first): import, progress, page viewer with region
boxes, review queue, corrections, consent screen for cloud checks, exports.
Needs the Flutter SDK on Deva's Windows PC.
