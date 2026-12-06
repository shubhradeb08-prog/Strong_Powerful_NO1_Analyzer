# Benchmark results (2026-12-03)

Engine: easyocr_local (on this computer, no cloud). Machine: Linux x86_64, CPU only. Cost per page: 0.

Synthetic pages only (generated text in FreeSans, made-up people), so these numbers describe this test set,
not real-world accuracy. Two new cases imitate a national ID card: `id_card_clean`, and `id_card_poor`, a
phone photo of a worn photocopy (grey paper, uneven light, low contrast, blur, noise, JPEG, low resolution).

"Before" is v0.1.4 (page read once, as captured). "Now" adds the cleaning and two reading passes below.
Field accuracy counts label/value pairs that match the source text exactly.

| Case | CER before | CER now | WER now | Fields before | Fields now | Low-tier share | Seconds |
|---|---|---|---|---|---|---|---|
| en_clean | 0.0458 | 0.0131 | 0.0952 |  |  | 0.2 | 10.75 |
| en_blur | 0.0131 | 0.0 | 0.0 |  |  | 0.2 | 6.76 |
| en_noise | 0.0065 | 0.0065 | 0.0476 |  |  | 0.2 | 6.79 |
| en_skew | 0.2092 | 0.1634 | 0.1905 |  |  | 0.0 | 7.11 |
| en_low_res | 0.0 | 0.0 | 0.0 |  |  | 0.0 | 6.44 |
| en_shadow | 0.0 | 0.0 | 0.0 |  |  | 0.2 | 6.24 |
| en_jpeg | 0.0915 | 0.0131 | 0.0952 |  |  | 0.0 | 6.4 |
| bn_clean | 0.0 | 0.0 | 0.0 |  |  | 0.0 | 5.83 |
| bn_blur | 0.1839 | 0.1839 | 0.3571 |  |  | 1.0 | 11.7 |
| bn_noise | 0.0 | 0.0 | 0.0 |  |  | 0.0 | 5.94 |
| bn_skew | 0.0 | 0.0 | 0.0 |  |  | 0.0 | 6.8 |
| bn_low_res | 0.069 | 0.0575 | 0.3571 |  |  | 0.25 | 5.19 |
| bn_shadow | 0.0 | 0.0 | 0.0 |  |  | 0.25 | 5.77 |
| bn_jpeg | 0.0115 | 0.0115 | 0.1429 |  |  | 0.25 | 5.83 |
| blank |  |  |  |  |  |  | 0.07 |
| form_fields | 0.012 | 0.012 | 0.0909 | 3/4 | 3/4 | 0.25 | 5.94 |
| id_card_clean | 0.0466 | 0.0212 | 0.1282 | 3/6 | 5/6 | 0.273 | 11.28 |
| id_card_poor | 0.2585 | 0.1314 | 0.359 | 1/6 | 3/6 | 0.6 | 8.48 |

Mean CER over the 15 text pages measured both times: **0.0428 before, 0.0307 now**. Mean WER: 0.1616 before, 0.0918 now.
Blank page: 0 characters produced (no invented text).

## What changed

1. **Cleaning before reading.** Each page is turned grey, enlarged so its short side is at least 800 px
   (at most 3.5x), gently denoised and lightly sharpened. Boxes are mapped back, so they still sit on the
   original page. Enlarging to 1000 px or more was measured too and was worse for small Bengali text
   (bn_low_res CER 0.18 at 1000, 0.15 at 900, 0.06 at 800, 0.05 at 700).
2. **Second reading for weak pages.** When at least 30% of lines are read with low confidence, the page
   is read again with stronger noise removal. For each line the more confident reading is kept and the
   other one stays as a candidate for review. Short pieces inside an existing line are not added twice.
3. **Label and value pairing.** Known labels on Bangladeshi IDs and bank forms (নাম, Name, পিতা, মাতা,
   Date of Birth, ID NO, mobile, account, amount, branch...) are recognised even with small OCR slips
   ("Date ol Birtn", "IDN0", "Narne"); a value split by a wide gap ("রহিমা     বেগম") is joined; labels without
   a colon work. NID numbers are checked for 10, 13 or 17 digits and mobile numbers for 01X + 8 digits.

Tried and rejected (measured worse): contrast stretching, light normalisation and black/white thresholding
before EasyOCR. They are still available in the app's Adjust panel for a person to try on one page.

## Line re-reading (v0.1.8)

After the page is read, pieces on one line ("Date of Birtn:" | "11" | "Sep" | "1983") are joined, and every
weak or split line is cut out and read again from six edited copies (as is, noise removed, local contrast,
levels, sharpened, darker). A word-by-word vote across the copies picks the reading; Latin-script lines are
read with EasyOCR's English-only model. The old reading is kept as a candidate. Turn it off with
`ANALYZER_LINE_REREAD=0`.

| Measure (18 synthetic cases) | Without re-read | With re-read |
|---|---|---|
| Mean CER | 0.0361 | 0.0192 |
| Mean WER | 0.1096 | 0.0585 |
| Seconds per page | 9.48 | 7.96 |
| Characters invented on blank page | 0 | 0 |

Per case: `en_skew` 0.163 -> 0.026, `bn_blur` 0.184 -> 0.126, `id_card_clean` fields 5/6 -> 6/6,
`id_card_poor` CER 0.131 -> 0.093 and fields 3/6 -> 4/6, `form_fields` 3/4 -> 4/4. `bn_low_res` got
slightly worse (0.058 -> 0.081). On one real worn photocopy shared by the user (kept out of the repo) CER
went from 0.27 to 0.11.

## NID-aware reading (v0.1.13)

On a National ID card the app now knows the order of the lines (নাম, Name, পিতা, মাতা, Date of Birth,
ID NO). When a name label is misread (for example মাতা read as "মতাঃব"), the single unused line in its
place is taken as that field and marked "Found by the NID card layout". Name words are compared with a
list of common Bangladeshi name spellings, with other edited copies of the same line, and with the English
name on the card; a likelier spelling is offered as a suggestion the person can accept with one click.
The text read from the page is never changed without that click.

| ID card case | Fields right as read | Fields right after accepting suggestions | Suggestions |
|---|---|---|---|
| `id_card_clean` | 6 / 6 | 6 / 6 | 0 |
| `id_card_poor` | 4 / 6 | 5 / 6 | 2 |

On the user's worn photocopy (kept out of the repo) the mother's line is now found, and the Bengali
name gets the right spelling from the English name. The first word of the mother's name is lost on that
copy and is not invented.

## Second Bengali reader: Tesseract "best" model (v0.1.14)

Stronger Bengali readers were tried on 2026-12-05. Surya and PaddleOCR could not be tested here (their
model downloads are blocked in the build environment), so no claim is made about them. Tesseract 5.3.4
was tested two ways:

- **As the page reader: worse.** It loses whole lines on noisy and shadowed pages, so EasyOCR stays the
  page reader.
- **As a second voter on weak Bengali lines: better.** When a weak Bengali line is read again from edited
  copies, Tesseract's `tessdata_best` Bengali model also reads three of the copies (as is, noise removed,
  local contrast) and its readings join the word vote. The small "fast" Bengali model that Linux packages
  ship gave no gain, so the installer bundles the "best" model (Apache-2.0).

| | before | with second reader |
|---|---|---|
| mean CER (18 cases) | 0.0192 | **0.0116** |
| mean WER | 0.0585 | **0.0426** |
| `bn_blur` CER | 0.1264 | 0.1034 |
| `bn_low_res` CER | 0.0805 | 0.0345 |
| `id_card_poor` CER | 0.0932 | 0.0339 |
| `id_card_poor` fields right as read | 4 / 6 | 5 / 6 |
| seconds per page | 7.96 | 8.66 |
| characters invented on the blank page | 0 | 0 |

No other case changed. On the user's worn photocopy (kept out of the repo) CER went from 0.11 to 0.09
and the mother's line is now read nearly right. Off switch: `ANALYZER_TESSERACT_VOTE=0`. Without the
`tesseract` program and `ben.traineddata` the service works as before.

## Worn NID names (v0.1.15)

A second worn card from the user (kept out of the repo) read as "আগিতুপ হক" / "AZIZULHACUE", with the
mother's label read as "যাতা" and "IDNQ". The text read did not change (CER 0.20), but the fields did:

| field | before | now (suggestion shown, applied only if accepted) |
|---|---|---|
| Bengali name | misread, no suggestion | right, from the English name |
| English name | two words joined | right, split into two name words |
| mother | not found (label misread) | found; right with the suggested spelling |
| date of birth | month misread | right, from another reading of the line |
| father | one word misread | still wrong: the misread word is not near a name word |
| ID number | one digit misread | still wrong |

Fields right: 0 of 6 before, 4 of 6 with suggestions in v0.1.15, **6 of 6 with suggestions in v0.1.16**:
common Bengali letter mix-ups on worn cards (ফ/শ, জ/ত, র/ব, ম/য, ন/ল …) now count as half a change, so
the father's misread word gets the right name, and the ID number gets the more confident reading of the
same line from the page's second pass. The user's first card is unchanged (CER 0.09). The synthetic benchmark is unchanged (mean CER
0.0116, same text in every case). A worn digit or a name the list does not know still needs checking
by eye or the Cloud check.

## What still fails

- Badly worn Bengali lines on photocopies (for example the mother's name) are still misread by the
  EasyOCR Bengali model. They are marked Low and listed under "To check"; a cloud check (Gemini, with your
  own key) is the way to fix them.
- `id_card_poor`: one of six fields is still wrong as read for the same reason.
- `bn_blur` (CER 0.10): heavy blur still loses Bengali vowel signs.

## Summary (now)

```json
{
  "cases": 18,
  "mean_cer": 0.0116,
  "mean_wer": 0.0426,
  "mean_cer_by_degradation": {
    "blur": 0.0517,
    "clean": 0.0,
    "jpeg": 0.0,
    "low_res": 0.0173,
    "noise": 0.0,
    "photocopy_photo": 0.0339,
    "shadow": 0.0,
    "skew": 0.0131
  },
  "mean_seconds_per_page": 8.66,
  "hallucinated_chars_on_blank": 0,
  "failed_cases": []
}
```

## Not measured yet

Handwriting, real scanned documents, Gemini (no key here), table cells. The tuning above was done on this
small synthetic set, so check it on your own non-sensitive samples:
`python -m ocr_service.benchmark.run --out bench_out`.
