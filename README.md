# Strong_Powerful_NO1_Analyzer

Document Analyzer / Extractor / Detector for images (JPG, PNG, TIFF, BMP,
HEIC), PDFs (text and scanned) and Word (DOCX). It finds page problems,
locates content regions, extracts text with coordinates and confidence, and
ranks uncertain regions for human review. It never presents unrecognised or
uncertain text as fact.

**Windows users: download `DocAnalyzer-Setup.exe` from the [latest release](../../releases/latest) and double-click it.** It installs the app, the reading service and the Bengali + English models in one go. Details and the developer setup: [docs/WINDOWS_SETUP.md](docs/WINDOWS_SETUP.md).

The installer is built by `.github/workflows/windows-installer.yml` (PyInstaller for the service via `packaging/build_service.py`, Inno Setup via `installer/DocAnalyzer.iss`). The installed app starts the service itself and stops it on exit.

![Review screen](docs/screenshots/app_review.png)

**Status: Stages 1 to 6 and 10 of 11.** Service with text recognition, the
Flutter app (Windows first, Android-ready), exports, form fields and the
benchmark harness. Windows packaging (MSIX) and Android camera capture need
a real Windows PC / phone and come next.
Text is read on your computer with EasyOCR (Bengali + English, free, no
account). Optionally, unclear regions can be sent to Google Gemini for a
second opinion, only when you approve it for that document. 

## What works today (all local, nothing is uploaded)

| Input | What you get |
|---|---|
| Text PDF | Native text blocks with page coordinates, headings, embedded images, rendered pages |
| Scanned PDF / photo | Quality report, page problems, 4 enhancement variants, and text lines read by EasyOCR with position and confidence (or block locations marked "not recognised" if OCR is not installed) |
| DOCX | Headers, footers, headings, paragraphs and tables (with cells) in document order |

Page problems detected: blank page, blur, low resolution, under/over
exposure, low contrast, noise, uneven lighting/shadows, cropped edges,
JPEG artifacts, rotation (EXIF/PDF), skew. Corrupt, truncated,
password-protected, oversized and over-long files fail with a clear code.

## Run the service

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r ocr_service/requirements-dev.txt
cp .env.example .env               # optional settings; never commit .env
uvicorn ocr_service.api.app:create_app --factory --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765/docs for the interactive API.

| Method | Path | Purpose |
|---|---|---|
| POST | `/documents` | Upload a file (multipart `file`, optional `options` JSON, optional `Idempotency-Key` header) |
| GET | `/jobs/{job_id}` | Status, stage name and progress % |
| POST | `/jobs/{job_id}/cancel` | Cancel; partial results are kept and marked |
| GET | `/documents/{id}/result` | Full provider-neutral JSON result |
| GET | `/documents/{id}/review` | Regions ranked for human review |
| POST | `/documents/{id}/corrections` | Correct a region; saved as a new result version |
| GET | `/documents` | List stored documents (no text) |
| GET | `/documents/{id}/export/{txt,json,csv,docx,pdf}` | Exports; `pdf` is a searchable PDF |
| GET | `/documents/{id}/pages/{n}/image` | Rendered page image |
| POST | `/documents/{id}/reprocess` | Re-extract from the stored original (history kept) |
| POST | `/documents/{id}/cleanup` | Remove rendered pages and variants |
| DELETE | `/documents/{id}` | Delete everything for a document |
| DELETE | `/documents?confirm=true` | Delete all stored documents |
| GET | `/providers` | Provider configuration status |

## Turn on text recognition (Stage 5)

EasyOCR runs on your computer. No account or card is needed.

```bash
# CPU-only PyTorch (much smaller than the default GPU build)
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r ocr_service/requirements-ocr.txt
```

Then set `EASYOCR_ALLOW_DOWNLOAD=1` in `.env` for the first run only. That
downloads the Bengali + English models (a few hundred MB) to
`EASYOCR_MODEL_DIR`. Set it back to `0` afterwards. Check
`GET /providers`: `easyocr_local` should say `configured: true`.

With EasyOCR ready, every upload is read locally by default. Text PDFs and
DOCX files are not OCR'd because their text is already exact.

### Optional: Gemini second opinion (cloud)

1. Create a free key at https://aistudio.google.com/apikey (Google account, no card).
2. Put it in `.env` as `GEMINI_API_KEY=...` on the computer running the service.
   Never put it in the app, in chat, or in Git.
3. For a document you are happy to send to Google, upload with
   `options={"provider_ids": ["easyocr_local", "gemini_cloud"], "allow_cloud_upload": true}`.

Only regions EasyOCR read with low confidence (or could not read) are sent,
at most `CLOUD_MAX_REGIONS_PER_DOC` per document. On the free tier, Google
may use what you send to improve its products, so do not send confidential
documents.

## The app (Flutter)

`lib/` holds the app: `models/`, `services/` (HTTP client for the service),
`providers/` (app state), `screens/`, `widgets/`, `exports/`, `utils/`.
It never calls a cloud provider itself; it only talks to the local service.

```bash
flutter pub get
flutter run -d windows        # or: flutter build windows --release
```

## Benchmark

```bash
python -m ocr_service.benchmark.run --out bench_out
```

Generates synthetic pages with known text (clean, blur, noise, skew, low
resolution, shadow, JPEG; English and Bengali; a blank page; a form) and
reports CER, WER, reading order, field accuracy, invented text on blank pages,
and time per page. Latest results: [docs/benchmark-results.md](docs/benchmark-results.md).

## Tests

```bash
python -m pytest      # service
flutter test          # app
```

Tests use only synthetic documents generated in code
(`ocr_service/tests/conftest.py`). See `docs/stage-1-4-report.md`.

## Privacy rules built in

- Local processing by default; a document can only leave the machine when
  the request sets `allow_cloud_upload: true`, names a cloud provider, and
  that provider is configured. Selecting a cloud provider without approval
  is rejected.
- Originals are written once and never overwritten; variants and results
  are stored separately; corrections create new result versions.
- File types are detected from bytes; filenames never become paths.
- Logs record ids, types and sizes only, never document text.
- Keys will live in server-side environment variables only.
