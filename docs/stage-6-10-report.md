# Stages 6, 10 and part of 11: report (2026-12-02)

## What was added
**Service**
- Form fields: label/value pairs ("Label: value" or side by side), two-column tables, checkboxes (ticked/empty/ambiguous), number and date checks, Bengali digits converted in `normalized_value` (values themselves are never changed).
- Exports: Word (.docx, low confidence highlighted yellow, fields table) and searchable PDF (invisible text at each region's position; Bengali searchable when a Bengali font is available, Nirmala UI on Windows).
- `GET /documents`, page image endpoint, `POST /documents/{id}/reprocess` (history kept), optional CORS for browser development only.

**App (Flutter, `lib/`)**: home with service and reader status, open document with stage-by-stage progress and Cancel, page viewer with colour-coded boxes, "To check" queue in review order, region details with other readings and "Save as checked", full text, fields, problems, cloud consent dialog (service, destination, data handling, explicit tick), export to five formats, settings (service address, reader status, delete all).

**Benchmark (`ocr_service/benchmark/`)**: synthetic fixture generator with manifest, metrics (CER, WER, order), runner writing JSON and Markdown. Results: `docs/benchmark-results.md`.

**Windows**: `setup_windows.bat`, `run_service.bat`, `run_app.bat`, `docs/WINDOWS_SETUP.md`.

## Tests run and results
- `python -m pytest`: **97 passed, 0 failed** (Linux, Python 3.13, EasyOCR installed).
- `flutter analyze`: no issues. `flutter test`: **5 passed** (Flutter 3.50.1).
- The app was built for the browser and run against the real service with a synthetic bilingual loan form (screenshots in `docs/screenshots/`). That check found and fixed a checkbox bug: round letters and letter holes were taken for boxes (24 false boxes, now exactly the 3 real ones; regression test added).
- **Not done here:** building the Windows .exe (needs Windows + Visual Studio) and running on an Android phone.

## Known limitations
- Skewed pages are the weakest case in the benchmark (English CER 0.21): OCR runs on the page as captured. Next: OCR on the deskewed copy with boxes mapped back.
- Label/value pairing is layout-based; it does not understand forms whose labels sit far from values.
- Checkbox detection expects printed square boxes; round radio buttons are not detected.
- Searchable PDF from photos uses 96 dpi page size; text positions match the image.
- MSIX packaging (Stage 8) and Android camera capture (Stage 7) still to do.

## Next
Stage 7 (Android capture) and Stage 8 (Windows MSIX installer) need a phone and a Windows PC. On the service side, the next improvement is OCR on deskewed pages.
