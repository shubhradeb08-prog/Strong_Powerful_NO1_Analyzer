# Run Document Analyzer on Windows

## Easy way: one installer

1. Open https://github.com/shubhradeb08-prog/Strong_Powerful_NO1_Analyzer/releases/latest
2. Under **Assets**, click **DocAnalyzer-Setup.exe** to download it (about 0.5 to 1 GB).
3. Double-click it. If Windows shows "Windows protected your PC", click **More info**, then **Run anyway**
   (the installer is not code-signed yet).
4. Click **Next** and **Install**. No administrator password is needed.
5. Open **Document Analyzer** from the desktop or the Start menu. The first start takes up to a minute
   while the reading engine loads.

Everything is inside: the app, the reading service and the Bengali and English reading models.
You do not need Python or Flutter. Documents stay on your PC.

- **Optional Gemini key:** in the app, click the gear icon (Settings). Under **Gemini cloud second opinion**,
  follow the three steps, paste the key and press **Save**. It works straight away, no restart.
  (Read the Gemini notes further down first.)
- **Problems:** Settings, then **Copy problem report**, and paste it into your message. The service log is
  `%LOCALAPPDATA%\DocAnalyzer\logs\service.log`.
- **Uninstall:** Windows Settings, Apps, Document Analyzer, Uninstall. Your stored documents in
  `%LOCALAPPDATA%\DocAnalyzer` are kept; delete them first from the app's Settings if you want them gone.

---

## Developer way: run from the source code

Two parts run on your PC:
1. **The analysis service** (Python). It reads the documents. Nothing leaves your PC.
2. **The app** (Flutter). It's the window you click in.

Allow about 1 hour the first time, mostly downloads. You need about 8 GB of free disk space.

---

## Step 1: Get the code

1. Open https://github.com/shubhradeb08-prog/Strong_Powerful_NO1_Analyzer
2. Click the green **Code** button, then **Download ZIP**.
3. Right-click the ZIP, choose **Extract All**, and extract to `C:\DocAnalyzer`.

(If you know Git: `git clone` the repository into `C:\DocAnalyzer` instead.)

## Step 2: Install Python (for the service)

1. Go to https://www.python.org/downloads/ and download **Python 3.13** for Windows.
2. Run it. **Tick "Add python.exe to PATH"** at the bottom, then click **Install Now**.

## Step 3: Set up and start the service

1. In `C:\DocAnalyzer`, double-click **`setup_windows.bat`**. It downloads about 1 GB and takes 10 to 20 minutes. Wait for "Setup finished".
2. Double-click **`run_service.bat`**. Keep this black window open while you use the app.
   The first start downloads the Bengali and English reading models once (a few hundred MB).
3. Check it works: open http://127.0.0.1:8765/providers in your browser. You should see `"easyocr_local"` with `"configured": true`.

## Step 4: Install Flutter (for the app)

1. Install **Visual Studio 2022 Community**: https://visualstudio.microsoft.com/downloads/
   In the installer, tick **"Desktop development with C++"** and install. Flutter needs this to build Windows apps.
2. Install **Git for Windows**: https://git-scm.com/download/win (keep all defaults).
3. Install Flutter. Use **one** of these:
   - **Easiest:** install **VS Code** (https://code.visualstudio.com/), add the **Flutter** extension, then press `Ctrl+Shift+P` and run **"Flutter: New Project"**. VS Code offers to **download the Flutter SDK**. Choose `C:\src` as the folder and let it add Flutter to PATH.
   - **Manual:** download the Flutter SDK zip for Windows from https://docs.flutter.dev/get-started/install/windows/desktop and extract it to `C:\src\flutter`. Then add `C:\src\flutter\bin` to your PATH: Start menu, type "environment variables", **Edit the system environment variables**, **Environment Variables...**, then under your user select **Path**, click **Edit**, then **New**, and paste `C:\src\flutter\bin`.
4. Open a **new** Command Prompt and run:
   ```
   flutter doctor
   ```
   The lines for **Flutter** and **Visual Studio** should have a green tick. Android lines can stay red for now.

## Step 5: Open the app

Double-click **`run_app.bat`** in `C:\DocAnalyzer`. The first time, it builds the app, which takes a few minutes. After that it opens straight away.

The app is also saved at `C:\DocAnalyzer\build\windows\x64\runner\Release\doc_analyzer.exe`. You can right-click it and choose **Send to, then Desktop (create shortcut)**.

---

## Using it

- Click **Open document** and choose a PDF, Word file or photo.
- Boxes on the page show how sure the reader is: **green** is high, **yellow** is medium, **red** is low, **grey** is not read, **blue** is checked by you.
- **To check** lists what you should look at first. Click an item, type the correct text, and press **Save as checked**.
- **Fields** shows form values (amounts, dates, checkboxes), with date and number checks. ID card labels such as নাম, পিতা, মাতা, Name, Date of Birth and ID NO are paired with their values, and NID and mobile numbers are checked.
- Every page is cleaned automatically before reading (enlarged, noise removed, sharpened; weak pages are read twice). Switch between **Original** and **Cleaned** above the page to see what was read.
- Weak Bengali lines get a second opinion from Tesseract's Bengali model, which is installed with the app and runs on your PC. Its readings only join the vote; nothing is sent anywhere.
- If a line is still wrong, click **Adjust image**: change brightness, contrast, black and white points, mid-tones, saturation, hue, sharpness, noise removal and resolution, or pick a preset (Faded photocopy, Blurry photo, Dark photo, Black and white). Hold **Hold to compare** to see the original. **Apply and re-read** reads the page again; the earlier result stays in the history.
- **Export** (download icon): Word, searchable PDF, TXT, CSV or JSON.

## Loan tools

Open **Loan tools** in the side menu.

1. Tick the documents of one loan file (for example the NID card photo and the loan application) and pick a template: *National ID card*, *Loan application*, *Loan sanction letter* or *Complete loan file*. You can make your own template with the **+** button (tick the fields it needs, or add a label exactly as your bank prints it).
2. The check shows every field as **Found**, **Check** (low confidence or failed a check), **Different** (for example the name on the NID differs from the application), **Missing**, or *Not found* for optional fields. Click the file name to open the page it came from.
3. **Amount in words**: wherever a document writes the amount in words ("One Lakh Twenty Five Thousand Taka Only" or "এক লক্ষ পঁচিশ হাজার টাকা মাত্র"), it is read back as a number and compared with the figures.
4. **Fill bank format (Word / Excel)**: choose your bank's own .docx or .xlsx form. The app fills
   - placeholders such as `{{name}}`, `{{father}}`, `{{nid}}`, `{{loan_amount}}`, `{{amount_in_words_bn}}`, `{{today}}` (a label also works, for example `{{পিতা}}`), and
   - printed labels with an empty space after them ("Mobile: ________", or a table/sheet cell "Name" with an empty cell to its right).
   Nothing already written in the form is replaced, and your form itself is not changed: you review the list of filled places and save a new copy. If the words and figures of the amount disagree, amount-in-words places are left empty on purpose. Use **Sample formats** to see an example. Old .doc/.xls files must first be saved as .docx/.xlsx; pictures inside Excel forms are not kept (Word forms keep them).
5. **Export to Excel**: one workbook with a row per document, a sheet of everything to check, and the amount-in-words results.
6. **Amount to words**: type any amount to get the words in English and Bengali (lakh/crore system), ready to copy.

## Name spellings on ID cards

Open a document and go to **Fields**. When a name looks misread, a box shows **Suggested** with the
reason (the English name on the card, another reading of the line, or a common name spelling). Press
**Use this spelling**, or **Type it myself**. The pencil next to any field lets you correct it directly.
Every change is kept in the document's history.

The English name helps even when the Bengali line is badly worn: if `Name:` reads as a common name
(two words read as one, such as "KARIMHASAN", are split), the Bengali spelling is suggested from it.
About 450 common Bangladeshi name words are known, including মৃত / মরহুম before a parent's name.
Misread labels such as "যাতা" (মাতা) or "IDNQ" (ID NO) are still recognised, and a date with a misread
month gets a suggestion when another reading or a one-letter fix gives a valid date. Letters often
confused on worn cards (ফ/শ, জ/ত/গ, র/ব, ম/য, ন/ল, ল/প, ূ/ৃ) count as half a change when a name is
matched, and an ID or mobile number gets a suggestion when another reading of the same line gives a
number one or two digits different with clearly more confidence.

## Names from the contents

After a document is read, a strip above the page shows a **Suggested name** with the reason:

- Any document: its type and key detail, for example `Loan application - Karim Hasan - 04-12-2026.pdf`
  or, for an NID card, `NID - KARIM HASAN - 1234567890.jpg` (front: English name + ID number, never the
  birth date) and `NID back - ময়মনসিংহ - issued 14-05-2008.jpg` (back: district from the address + issue date).
  The printed header and the notice on the back never name the file.
- A circular, office order or notice: subject + its own reference (স্মারক / সূত্র / Ref) + issue date,
  and the regulator's circular it follows, for example
  `কৃষি ও পল্লী ঋণ নীতিমালা বাস্তবায়ন - Ref প্রকা-ঋণ-২০২৬-১৪৫ - 05-12-2026 (BB ACSPD Circular No. 04 - 02-12-2026).pdf`.
  A Bangladesh Bank circular itself is named by its own number: `... - BB BRPD Circular No. 12 - 10-03-2026.pdf`.

Press **Use this name**, or **Edit** to change it first (the rename button in the top bar does the same at
any time). Tick **Also save a copy of the original file with this name** to save the uploaded file again
under the new name. The file you uploaded is never renamed or changed. Dates are written day-month-year;
Bangla-calendar dates are not converted. The vault has a **Circulars and instructions** category for these.

## NID cards: printed text, the back, signature marks

Much of an NID card is printed the same on every card. The app knows that text and compares it with what was read:

- **Front**: "গণপ্রজাতন্ত্রী বাংলাদেশ সরকার", "Government of the People's Republic of Bangladesh",
  "NATIONAL ID CARD / জাতীয় পরিচয় পত্র". A misread header line gets the printed wording as a suggestion.
  Marks left of `Date of Birth` (the holder's signature is printed there) were read as letters such as
  "য দচক"; the line gets a suggestion without them, and those readings no longer show under Other readings.
- **Back**: the notice "এই কার্ডটি গণপ্রজাতন্ত্রী বাংলাদেশ সরকারের সম্পত্তি…" (two lines), "প্রদানকারী কর্তৃপক্ষের
  স্বাক্ষর" and "প্রদানের তারিখ". The address lines under ঠিকানা become one **ঠিকানা** field; address labels
  (বাসা/হোল্ডিং, গ্রাম/রাস্তা, ডাকঘর), the 64 district names, common address words and name words one or two
  letters off get a suggested spelling, and words read as one are split ("সদরসিলেটসিটি" → সদর সিলেট সিটি).
  The issue date gets a suggested reading when its slashes were lost ("২২০০৩ ২০০৮" → 22/03/2008).

These show under **To check → Suggested corrections** with **Use** and **Use all**, and on the selected line.
Nothing changes until you press Use; using a line suggestion also updates the ঠিকানা field. Names, house
names and numbers that are not common words cannot be checked this way: compare them with the card, or use
**Ask an AI**. Documents read by an older version get these suggestions when opened.

## SutonnyMJ (Bijoy) and Unicode Bengali

Many bank forms are typed in **SutonnyMJ** with the Bijoy keyboard. Such files hold Bijoy codes, not real
Bengali letters ("Kwig nvmvb" is করিম হাসান), so text copied out of them looks like English gibberish, and
Unicode Bengali typed into them shows wrong letters. The app handles both:

- **Opening a Word file typed in SutonnyMJ** (or any "MJ" font): its text is converted to real Bengali
  so it can be read, searched and copied. The file itself is not changed.
- **Filling a bank format typed in SutonnyMJ** (Loan tools): places whose font is SutonnyMJ get their
  values in Bijoy codes, so they show correctly in that font. Places in other fonts get Unicode. English
  letters in a SutonnyMJ place are reported, because that font draws them as Bengali signs.
- **Export → Word, Bengali in SutonnyMJ**: Bengali is written in SutonnyMJ (Bijoy), English and numbers
  in Times New Roman. The normal Word export uses Unicode Bengali (Nirmala UI, Nikosh or Kalpurush).
- **Loan tools → Unicode ↔ SutonnyMJ**: paste text and convert either way, then copy it.

When to use which: use Unicode for anything new, for email, the web, search and other programs. Use
SutonnyMJ only to match an existing bank form or office that still works in Bijoy. The SutonnyMJ font
itself must be installed on the PC to see Bijoy text as Bengali.

## Documents vault

Open **Vault** in the side menu. Every paper is filed by category and subcategory (Identity and KYC,
Loan papers, Property and collateral, Business papers, Income and tax, Bank account papers, Letters and
certificates, Education, Other). Each subcategory shows its key topics, how the paper is used and when it is
needed.

- **File my documents** suggests a place for every analysed document from words read on it (for example
  "ID NO" and the father's and mother's names for an NID card), and shows those words. Untick or edit
  anything before filing.
- **New entry** files one paper, or writes a note with no document. Add key topics, how and when to use it,
  tags and a valid-until date.
- **Expired or due soon** lists papers whose valid-until date has passed or falls in the next 30 days
  (trade licence, valuation, reply deadlines).
- The search box looks in titles, topics, notes and the document's own text, in Bengali and English.
- **Excel index** saves the whole vault and the guidance as a workbook.
- Add your own subcategories (or a whole new category) with the folder button next to Categories.

Every change to an entry is saved as a new version; removing an entry never deletes the document.
The guidance is general practice; your bank's own circulars come first.

## Optional: Gemini second opinion (no card needed)

1. Sign in at https://aistudio.google.com/apikey with a Google account and click **Create API key**.
2. Open `C:\DocAnalyzer\.env` in Notepad and paste the key after `GEMINI_API_KEY=`. Save the file.
3. Close and reopen `run_service.bat`.
4. In the app, a **Cloud check** button appears on documents. It asks you before sending anything.
   On the free tier Google may use what you send to improve its products, so **don't use it for confidential customer documents**.

## Common problems

| Problem | Fix |
|---|---|
| App says "Analysis service is not running" | Start `run_service.bat` and keep its window open, then press Refresh in the app. |
| `setup_windows.bat` says Python was not found | Reinstall Python 3.13 and tick "Add python.exe to PATH". |
| `flutter` is not recognized | Open a **new** Command Prompt after installing Flutter, or check the PATH step. |
| `flutter build windows` asks for Visual Studio | Install Visual Studio 2022 with "Desktop development with C++". |
| Reading is slow | Normal on a PC without a graphics card: about 5 to 10 seconds per page. |
| Delete everything stored | App, then **Settings**, then **Delete all stored documents**. Files are kept in `%LOCALAPPDATA%\DocAnalyzer\data`. |

## Ask an AI (no API key needed)

When a card is still misread, open it and press **Ask an AI**.

1. Pick an AI: Claude, Gemini, ChatGPT, Grok or Perplexity. Use your own account on that site.
2. Press **Open**, then **Copy picture** and paste it in the AI chat (Ctrl+V), then **Copy prompt**, paste it and send.
   If the picture does not copy, use **Save picture** and add the file in the chat.
3. Copy the AI's whole answer and paste it into the app, then press **Add answer**.
4. If items say "Needs a second AI" or "Answers disagree", pick another AI and repeat.

The app compares every answer field by field with the others and with its own reading. A value gains points
for each AI that gives it, for matching the app's reading or suggestion, for passing the ID-number and date
checks, and (Bengali name) for matching the English name. Nothing is saved until you tick the items and press
**Use these values**; the earlier reading stays in the history. The app itself sends nothing to any AI.

## Version and updates

Settings shows the app and service version and a **Check for updates** button. When a newer installer is
released, a strip at the top offers **Download update**. Documents read by an older version show a
**Read again now** button, because the newer reading rules only fully apply when the card is read again.

## Bengali letters look broken

The app now carries its own Bengali font (Hind Siliguri, SIL Open Font License), so conjuncts and vowel signs
are drawn the same way on every PC instead of depending on the Windows fonts. Readings with letter marks that
cannot stand where they are (for example two vowel signs on one letter, "প্রসঙ্গেো") are tidied when a document
is read; press **Read again** on older documents. Text shown as Latin letters such as "Kwig" is SutonnyMJ
(Bijoy) text: convert it in Loan tools → Unicode ↔ SutonnyMJ.

When the letters themselves look right but the words are wrong (for example "হসলাম" for ইসলাম), that is
the reader misreading a worn print, not the font. See "NID cards" above, or use **Ask an AI**.

## Loan tools, Vault and Google Drive

- **Loan tools → From Vault** adds the documents of chosen vault entries to the loan file.
- After **Fill bank format** or **Export to Excel**, choose where to keep the file: this computer, **the Vault**
  (kept with a vault entry, for example the borrower's loan file; a file with the same name is never replaced),
  or **Google Drive**.
- Google Drive uses **Google Drive for desktop** with your own Google sign-in: files are saved into
  "Document Analyzer" in your Drive folder and Drive uploads them. Settings shows the folder it found.
- **Import from Drive / folders** (top bar) copies files from Google Drive or from folders you add in Settings
  (for example other programs' data folders). The app only reads those folders; it never changes, moves or
  deletes anything in them.
- Removing a vault entry moves it, with its files, to the vault's `_removed` folder instead of erasing it.

## Folders: work with Loan Suite, My Vault and Google Drive files

The **Folders** page lists the papers (PDF, Word, Excel, pictures) in Google Drive and in the folders added
under **Set up folders** (for example Loan Suite's and My Vault's data folders). For each file:

- **Open** it in the program Windows uses for it.
- **Save a copy** to this computer, the Vault or Google Drive.
- **Share**: copy the file and paste it (Ctrl+V) into WhatsApp, Gmail or Outlook; or put a copy in Google
  Drive and share a link from there; or show it in Explorer.
- **Read it in this app** (a copy is analysed).
- **Change it**: the app opens the program the file belongs to (for example My Vault), so that program's
  admin and permissions decide. Document Analyzer itself never changes, moves or deletes anything in these
  folders.

### My Vault shared folder

My Vault's **Permission center** has a **Shared folder**: one folder that My Vault, Loan Suite and Document
Analyzer all use. Choose the same folder in Document Analyzer under **Set up folders → My Vault shared folder**.

- **From My Vault**: files My Vault puts in the shared folder's `from-vault` show on the Folders page under
  their My Vault titles, with reference and date from My Vault's `manifest.json`. They are only read here.
- **Send to My Vault**: in **Share** on the Folders page (for example a Loan Suite output) and in **Save** for
  files the app makes. A copy goes into `to-vault`; an existing file is never replaced. In My Vault, press
  **Import from to-vault** and approve the files you want.
- My Vault on the phone keeps its files in its own storage and does not use the shared folder.
