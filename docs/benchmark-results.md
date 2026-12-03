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

## What still fails

- `id_card_poor`: three of six fields are still wrong because the Bengali letters themselves are misread
  ("নাম" read as "দম", "রহিমা" as "ররিম]"). Pairing is right; the reading is not. These lines are marked
  Low/Medium and appear under "To check". A cloud check (Gemini, with your own key) or the Adjust panel is
  the way to fix them today.
- `bn_blur` (CER 0.18): heavy blur still loses Bengali vowel signs.
- `en_skew` (CER 0.16): a 4 degree tilt splits the first line.

## Summary (now)

```json
{
  "cases": 18,
  "mean_cer": 0.0361,
  "mean_wer": 0.1096,
  "mean_cer_by_degradation": {
    "blur": 0.092,
    "clean": 0.0116,
    "jpeg": 0.0123,
    "low_res": 0.0288,
    "noise": 0.0032,
    "photocopy_photo": 0.1314,
    "shadow": 0.0,
    "skew": 0.0817
  },
  "mean_seconds_per_page": 6.85,
  "hallucinated_chars_on_blank": 0,
  "failed_cases": []
}
```

## Not measured yet

Handwriting, real scanned documents, Gemini (no key here), table cells. The tuning above was done on this
small synthetic set, so check it on your own non-sensitive samples:
`python -m ocr_service.benchmark.run --out bench_out`.
