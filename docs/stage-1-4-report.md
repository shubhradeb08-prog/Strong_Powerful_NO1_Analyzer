# Stages 1 to 4 report (2026-12-02)

## Decisions in effect
- First provider to evaluate: Azure AI Document Intelligence, free tier (Stage 5).
- Local preprocessing before upload: yes.
- Android: not in the first implementation (Stage 7).
- Cost: provider-neutral prototype first (this stage, no paid service).

## Files added
- `ocr_service/domain/` contract (`models.py`), confidence tiers and review ranking, reading order
- `ocr_service/config.py`, `storage.py`, `validation.py`, `pipeline.py`, `jobs.py`
- `ocr_service/preprocessing/` loader (EXIF, HEIC, multi-page TIFF), quality metrics, deskew, enhancement, variants, page-problem and layout detection
- `ocr_service/pdf/reader.py`, `ocr_service/docx/reader.py`
- `ocr_service/providers/` interface, registry, consent gate (no providers registered)
- `ocr_service/export/basic.py` TXT, JSON, CSV
- `ocr_service/api/app.py` FastAPI service
- `ocr_service/tests/` 44 tests, synthetic fixtures only
- `.github/workflows/service-tests.yml`, `.gitignore`, `.env.example`, `pyproject.toml`

## Setup commands
See README "Run the service". Python 3.13; pinned versions in `ocr_service/requirements.txt` were installed and tested.

## Tests run and results
`python -m pytest` on Linux, Python 3.13: **44 passed, 0 failed**.
Areas covered: file validation, PDF rendering and text, DOCX extraction, EXIF orientation, deskew (known angles of -4 and +3 degrees recovered within 0.6 degrees on a synthetic page), page-problem detection, variant provenance and non-destructive processing, reading order with two columns, confidence ranking, cancellation with partial results, idempotency, corrections versioning, exports, delete/cleanup, path traversal, consent gate, secret scanning, no document text in logs.
Not yet covered (need Stage 5+): provider routing, timeouts, malformed provider JSON, rate limits.

No OCR accuracy is claimed. No benchmark has been run.

## Fixture manifest
All fixtures are generated in `ocr_service/tests/conftest.py`: rendered text pages (OpenCV Hershey font), text PDFs and image-only PDFs (PyMuPDF), a DOCX (python-docx), a password-protected PDF, and corrupt byte strings. No real documents.

## Known limitations
- Text is only extracted where the file already contains it (PDF text layer, DOCX). Scans and photos get layout boxes with text marked "not recognised" until a provider is configured.
- Printed vs handwriting classification is left "unknown" locally on purpose; it needs a handwriting-capable provider.
- Orientation of 90/180-degree rotated scans with no EXIF/PDF metadata is not detected yet (needs OCR signals).
- Quality thresholds are starting values, to be tuned with measured samples in Stage 10.
- Jobs live in memory; a service restart loses job status (results on disk are kept).
- DOCX and searchable-PDF exports, field/form extraction and table OCR come later.
- Flutter app not started; the Flutter SDK was not available in this environment.

## Next stage
Stage 5: Azure AI Document Intelligence adapter (Read + Layout models) behind the provider interface, consent screen data (destination and retention), region routing, handwriting flags, confidence-based fallback rules. Needs: an Azure resource endpoint and key set as environment variables on the service host.
