# Analyzer test papers (sample set, 6 Dec 2026)

নমুনা কাগজ: সব নাম, নম্বর, ব্যাংক, অফিস ও মৌজা কাল্পনিক। কোনো আসল গ্রাহকের তথ্য নেই।
Every person, number, bank, office and mouza here is made up. No real customer data.

## What is in it
Six papers about one made-up borrower (Md. Shafiqul Islam / মোঃ শফিকুল ইসলাম) and his land chain,
so a whole loan file can be cross-checked:

| Paper | Language | App template |
|---|---|---|
| loan_application_en | English | loan_application |
| loan_application_bn | Bangla (Bangla digits, lakh grouping) | loan_application |
| sanction_letter_en | English | sanction_letter |
| khatian_bn | Bangla, with a dag table | none yet (land) |
| mutation_bn | Bangla | none yet (land) |
| dakhila_bn | Bangla | none yet (land) |

Each paper comes as:
- `images/<paper>_clean.png` (1240x1754, same size as the repo benchmark)
- `images/<paper>_skew.png` (turned 4 degrees)
- `images/<paper>_photocopy.jpg` (phone photo of a worn photocopy, same settings as the repo's id_card_poor)
- `pdf/<paper>_scanned.pdf` (image-only PDF)
- `pdf/loan_file_bundle_scanned.pdf`: all six clean pages in one 6-page PDF

## Answer list
- `manifest.json`: same case fields as `ocr_service/benchmark/fixtures.py` (case_id, file, lines,
  degradation, params, fields), plus paper_id, doc_type, language, template and field_keys
  (label -> KNOWN_LABELS key, or a new land key such as khatian_no, mouza, dag_no).
- `expected_fields.csv`: one row per field (paper, label, key, value, loansuite_key). Opens in Excel.
  `loansuite_key` is the LoanSuite field the value fills (empty where LoanSuite has none, such as
  the amount in words, which LoanSuite writes itself).
- `expected_loansuite_values.csv`: the values LoanSuite should get when all six papers are read as
  one case, typed the LoanSuite way (amounts as digits, dates dd.mm.yyyy, land in acres), with the
  land schedule's dag rows. Also in `manifest.json` under `loansuite`.

Fields are compared the way `benchmark/run.py` does: the label exactly as printed, and the value
exactly as printed (spaces collapsed).

## Scripts
- `make_papers.py OUT_DIR FONT_DIR` rebuilds everything (FONT_DIR = the app's assets/fonts).
- `check_loansuite.py REPO_DIR manifest.json` reads all six papers as one case with the app's
  LoanSuite part (branch loansuite-fields) and compares with expected_loansuite_values.csv.
- `check_fields.py REPO_DIR manifest.json` feeds the expected lines to the app's own field pairing,
  as if OCR were perfect, and compares with the answer list.

## Known result (checked 6 Dec 2026 on branch windows-installer, 715e4d1)
With perfect text, 65 of 66 fields pair as expected. On the sanction letter, the closing line
"Branch Manager, Shaplapur Branch" is taken as a second Branch field and replaces "Branch: Shaplapur".

## LoanSuite update (6 Dec 2026, branch loansuite-fields)
Land labels now have keys in the app, so two keys in the answer list were renamed to the app's:
total_land -> land_area and case_no -> mutation_case_no. Fields still pair 65 of 66 (same Branch
line as above), and 39 of 39 LoanSuite values come out as expected.
