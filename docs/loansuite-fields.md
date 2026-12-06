# LoanSuite fields

The analyzer can now give its readings to LoanSuite in LoanSuite's own field keys, so a case's
forms can be filled from the scanned papers. Code: `ocr_service/loansuite/`, routes in
`ocr_service/api/loansuite_routes.py`, tests in `ocr_service/tests/test_loansuite.py`.

## Which fields
`catalog.py` lists the LoanSuite fields the analyzer knows: key, Bangla and English name, kind
(মানের ধরন), group (দল), how often it repeats (case, guarantor, land schedule, dag row) and where
the value comes from:

- **from a paper**: the analyzer reads it (NID card, loan application, sanction letter, khatian,
  mutation order, land tax receipt, deed).
- **typed**: the officer types it (letter date, second officer, sanction date, branch manager).
- **computed**: LoanSuite works it out (total land area from the dag rows).

Key status says how sure the key itself is:

- **documented**: written in LoanSuite's manuals or Excel guide (for example `proprietor_name_bn`,
  `father_name`, `mobile_no`, `guarantor_mobile`, `loan_amount`, `letter_date`,
  `land_deed_no_date`, `row.khatian_brs`, `row.area`, `land_total_area`).
- **suggested**: the field exists in LoanSuite but the manuals don't show its key (for example
  `nid_no`, `guarantor_nid`). Reading the user's own export (below) replaces these with the real keys.
- **screen**: a box on LoanSuite's land schedule screen (district, upazila, mouza, JL number).

## The user's own fields
LoanSuite's Excel screen exports its forms and fields as `LoanSuite_ফর্ম_ও_ঘর.xlsx`. Give that file to
`POST /loansuite/setup` and the analyzer reads the sheets ফর্ম, ঘর and বসানো ঘর to learn every field
key and which form uses it. Each field is matched to what the analyzer can read: by key, by its
Bangla or English name, or by a label the analyzer knows. Fields no form uses are left out. Only
the field list is kept (in the data folder, `_loansuite/profile.json`); the text around placed
fields is not, since it can hold the bank's own form wording.

## Values for a case
`POST /loansuite/values` (JSON) and `POST /loansuite/values.xlsx` (Excel) take the case's documents,
each with a role:

| Role | Papers |
|---|---|
| `borrower` (default) | the borrower's NID, application, sanction letter |
| `guarantor:1`, `guarantor:2` | each guarantor's NID and form; never guessed |
| `property:1`, `property:2` | each land schedule's khatian, mutation order, tax receipt, deed (land papers default to `property:1`) |
| `property:1:baya1` .. `baya3` | that schedule's chain deeds |

Values are typed the way LoanSuite wants them: amounts as digits (350000), dates dd.mm.yyyy,
land in acres (0.4100), NID, mobile and account numbers as digits. A deed, mutation case or tax
receipt number is joined with its date ("842/2025-26, তাং 15.09.2025"). Each value has a sure %
(LoanSuite's "accept all sure" takes 80 and above), the paper and field it came from, and a note
when it needs checking: papers that disagree, a date whose day and month could be swapped, a
name found only in English, and so on. A Bangla and an English spelling of the same name are not
counted as a disagreement.

The dag table follows LoanSuite's columns: SA/RS khatian, BRS khatian, mutation khatian, SA/RS
dag, BRS dag, class, area (acres). The khatian's type comes from its title (বি.এস. → BRS,
এস.এ./আর.এস./সি.এস. → SA/RS); a mutation order's new khatian goes on the rows of the dags it lists.
The rows' total is checked against the total written on the papers.

LoanSuite's own Excel import changes forms and fields, not a case's values, so the Excel file is
for the officer to type from or to check LoanSuite's Papers screen against. Its sheets: নির্দেশনা,
ঘরের মান, দাগ, হাতে লিখুন (fields no paper gave).

`GET /loansuite/fields` and `GET /loansuite/fields.xlsx` give the field list (the user's own when
their export was read, else the catalogue).

## Also changed
`forms/fields.py` now knows land-paper labels (খতিয়ান নং, মৌজা, জে.এল. নং, দাগ নং, নামজারি মোকদ্দমা নং,
রসিদ নং, দলিল নং and others), the e-TIN, trade licence and reference numbers. Without a colon, a
land-record number label needs a digit after it, so a dag table's header line is not read as a
dag number. A custom template field called "Land Area" now uses the known `land_area` key.

## Not done yet
- The Flutter app has no screen for this yet; the routes are ready for one.
- Vehicle registration (blue book) is listed but not read.
