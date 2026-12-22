# Medical Records Uploader

A Windows desktop program that uploads scanned patient paperwork into **SIS Complete**.
It reads each scanned PDF with OCR, finds the patient and the right case in SIS, attaches the
file, and finishes the paperwork step. You watch, answer a question now and then, and check the
results window at the end.

It has two modes:

| Mode | What goes in the folder | What the program does |
|---|---|---|
| **Records** | 3 PDFs per patient, in order: facesheet + receipt, ID + insurance cards, medical record | Reads the MRN and Date of Service from the facesheet, attaches the 3 files to that case, and can close (sign) the case |
| **Pathology** | 1 PDF per specimen report (for example Quest or Sun Clinical) | Reads the patient's name and DOB (or chart ID) and the Collected / Procedure date, attaches the report to that case's Specimen Results, and marks it Reviewed |

See [CHANGELOG.md](CHANGELOG.md) for what changed and when.

## Getting the program

On GitHub, open the repository's **Releases** page and download the newest
`Medical-Record-Upload-<version>.zip`. Unzip it where you want the program to live (for example
in your Videos or Documents folder), then follow Setup below. The zip has the program and, in
`Setup/`, the installers for Python, Tesseract and Poppler (their licences and source links are
in `Setup/THIRD-PARTY.md`). It does not have `app/data/site.json`
(this center's details), your logs or your upload history: those stay on each computer.

## Setup (once per computer)

1. Install (the release zip has the installers in `Setup/`):
   - **Python 3.8 or newer** (python.org; `Setup/python-manager-*.msix`)
   - **Google Chrome**
   - **Tesseract OCR**, the Windows build from UB Mannheim (github.com/UB-Mannheim/tesseract/wiki;
     `Setup/tesseract-ocr-w64-setup-*.exe`)
   - **Poppler** (turns each PDF page into a picture for the OCR) needs no installing. The
     program unpacks `Setup/Release-*.zip` into `app/poppler/` the first time it starts and
     always uses that copy, never one on the PATH. To update Poppler, put a newer zip from
     github.com/oschwartz10612/poppler-windows/releases in `Setup/`. The program unpacks it at
     the next start and removes the old copy.
2. Run `Setup/setup.bat`. It installs the Python packages listed in `requirements.txt` (selenium,
   pytesseract, Pillow, pdf2image and sv-ttk, at the versions the program was tested with).
   sv-ttk only gives the window its Windows 11 look; without it the program works with the plain look.
3. Double-click `Setup/make_shortcut.bat`. It creates the **Medical Records Uploader** shortcut
   in the project folder, pointing at the Python that has those packages. To pin it, right-click
   it, then **Show more options > Pin to taskbar** (or Pin to Start). Run it again after Python is
   reinstalled or updated to a new version.
4. Copy `app/site.example.json` to `app/data/site.json` and fill in this center's details: the SIS
   Complete web address and the ordering physicians (`"Last, First"`). A line on a report that is
   only one of these doctors' names is never taken as the patient. This file stays on the
   computer and never goes to GitHub. Without it the program still starts, but the URL box is
   empty and the startup log says so. Optionally add `"private_words"`: other details that must
   never be committed, such as the street, city or the center's initials (see For developers).
5. Sign in to SIS once in the program's own Chrome profile. Open the program; it starts Chrome
   with the `SeleniumProfile` profile. Sign in to SIS Complete there and finish MFA. The sign-in
   is remembered for later runs.

**Updating:** close the program and open it again. The first lines of the log then list what's
new since you last opened it (the newest 8; all of them are in `CHANGELOG.md`).

## Using it

1. **Start the program:** double-click the **Medical Records Uploader** shortcut (or its taskbar
   pin). The program window opens, and Chrome opens on SIS. If the shortcut is missing, run
   `Setup/make_shortcut.bat` again; `app/launch.bat` also starts the program.
   If the program can't start, a message box says why, and the details are saved to
   `app/data/logs/startup_error.txt`.
2. **In Chrome:** sign in to SIS if asked, and switch to Nursing.
3. **In the program:**
   - Choose **Records** or **Pathology**. If the scans plainly are the other kind (a few seconds
     after the folder opens), the program asks whether to switch.
   - Click **Browse** and pick the folder of scans. **Each mode remembers its own folder** (the
     one its last Check Files used), so Records and Pathology scans can live in different
     folders: the program opens the saved mode's folder at startup, and switching mode opens
     that mode's folder, while you sign in to SIS its scans are read in the background. A
     folder you picked with Browse stays on mode switches until Check Files has used it. Once a
     folder is all uploaded, the program opens the newest folder beside it that still has scans
     to upload and is **named like it but for its digits** (Scan 0501 → Scan 0502; each day's
     scans arrive as a new folder), never the other mode's folder or an unrelated one, and the
     log says so. Check the folder name before you start. The folder can't be changed while a
     run or Check Files is going. If the program is left open, it does the same when a
     new folder of scans appears: once the open folder is all uploaded and nothing is running,
     it opens the new folder and the log says so. A folder you browsed back to on purpose stays
     open. Scans added to the open folder later (the scanner still going) are noticed too: the
     file count is updated and they are read in the background.
4. **Click Check Files** (or go straight to Start Processing, which runs Check Files first when
   it hasn't been run for this folder and mode). The status beside it shows where it is
   ("Reading 7/20 · about 40 s left", "Checking in SIS 3/12", "Waiting for your answer…").
   This does two things before anything is uploaded:
   - It reads every scan, three at a time, so this part takes less than half as long as
     before. Most of this is already done by the time you click: as soon as the program opens
     (or you pick a folder or mode), it reads the scans in the background while you sign in to
     SIS, and Check Files uses those readings. Scans that arrive later are read the same way,
     quietly: the file count above shows them, with no log line per scan. After Check Files, the
     log says **once** that new scans arrived (in Records, how many patients that is) so you know
     to click Check Files again; after that, the status beside Check Files keeps the count
     ("✓ 52/52 MRNs ready · 6 new since"). The log still lists the files one by one, in folder order.
     A facesheet is read top half first, where its MRN and Date of Service are (about 37% faster);
     the whole page is read only when either is missing there. If a name, MRN or date
     can't be read, it first reads the scan a second time with a despeckle filter (it removes
     dots and dust, as on a dirty scanner glass or a faxed page), and only then asks you to type it.
     The question shows a picture of the top of the scan (MRN, name and dates), so you can read
     it there without opening the PDF.
   - It looks up every patient in SIS and finds the case the run will use. In Records it also
     compares the facesheet's DOB with the birth date SIS shows for that MRN: when they differ,
     the MRN was probably misread as another patient's, so that chart is never opened and you are
     asked (an MRN you type yourself isn't held to the facesheet's DOB). When the MRN can't be
     read, finds nobody, or belongs to someone with another DOB, it first looks the patient up
     by the facesheet's name and DOB: if SIS has exactly one such patient, and that patient
     has the case on the date, that MRN is used and nothing is asked. A patient it can't
     confirm (not found, more than one match, or the case missing) is looked up **once more
     automatically** at the end, because SIS is sometimes slow to list a patient or draw a case.
     Only a patient that fails both times brings up a **"Check in SIS"** box, which asks you about
     it now, not halfway through the run.
   - **What Check Files finds is remembered, even after the program is closed** (in
     `app/data/check_results.json`): each scan's MRN or name + DOB, its dates, what you typed,
     and that SIS found the patient and case. The next Check Files on those scans, after a
     restart too, doesn't read them again, doesn't ask again, and doesn't look those patients up
     in SIS again; the log marks each one "remembered". A scan that was changed (rescanned) is
     read again; its SIS check still counts only if it reads the same MRN and date. A patient you
     skipped in "Check in SIS" is looked up again next time. Only **Clear History** forgets it.
   - **How long the run will take:** when Check Files finishes, the log and the status beside
     Check Files give an estimate (for example "~25 min"), from how long your recent runs took
     per patient (Records) or per report (Pathology) on this computer. It appears after your
     first run of that mode, and the progress bar's countdown starts from it too.
5. **Click Start Processing.** If Check Files hasn't run yet, it runs first and the run then
   starts by itself, so every question comes at the beginning and you can walk away once the
   run has started. Under the progress bar, live counts show how many are **✓ uploaded**,
   **✗ failed** and **↷ skipped** so far. The program goes through each patient on its own. You can minimize
   Chrome; it keeps working. Each run is numbered: it starts and ends with a coloured bar in the
   log (**RUN 2 · Pathology · folder · started 15:46** ... **END OF RUN 2**), each run in a
   different colour, and every patient heading says which run it belongs to. Check Files has its
   own grey bar.
6. **At the end,** the results window lists every file:
   - **green:** done;
   - **amber "Check case":** a Pathology report whose date couldn't be read, so the program chose
     the case itself. Glance at it in SIS;
   - **red:** failed, with the reason.

   **Copy MRNs (N)** copies the MRN of every patient in the list (a failed upload, a case not
   closed, an incomplete profile), each once, separated by commas, ready to paste. Patients you
   skipped on purpose are left out. In Pathology, a report searched by chart number counts too.

   **Show in SIS** opens the selected row's patient in the program's Chrome and brings Chrome to
   the front, so you can fix the case by hand. It only searches and opens the chart: it never
   opens a case, uploads, or signs. When the search fits more than one patient, the list is
   left open in Chrome for you to pick from.

   When the run reaches the end, every failed upload is first **tried once more by itself**,
   without asking (most failures are SIS being slow for a moment; parts already uploaded are not
   uploaded again). Only what still fails is offered in a **retry box**, where you can correct the
   search text or MRN, or click Skip.

   With Auto-close on, a case whose closing failed with an error is also **closed once more by
   itself** at the end of the run. What still doesn't close goes to Close Unclosed Cases.

### Options

- **Mode:** Records or Pathology.
- **Auto-close case after upload** (Records, **ticked by itself whenever you switch to Records**;
  untick it for a run that shouldn't close cases): signs the case once all required files are attached
  (Facesheet + receipt, ID + Insurance Cards, Medical Record, Signed Op Note). When the only
  missing file is the Signed Op Note, the program opens the case's **Physician → Op Notes** in
  SIS: if an op note there is signed ("Signed By:") and has real content (at least 20 words after
  its headings, not counting the heading names), that counts and the case is closed. An empty
  list, an unsigned note or a signed but (nearly) blank one leaves the case open, and so does a
  page it can't read. With several notes, each signed one is opened until one has content. A
  note's text can take SIS a few seconds to load: the program waits up to 6 s, and a signed note
  whose text never loads is "can't tell" (listed as "op note text didn't load in SIS"), never
  counted as blank, and checked again by Close Unclosed Cases. Once the **whole Physician
  section is signed**, SIS shows "Signed" instead of the Op Notes link: the program then opens the
  section's printed report and looks for the op note there, with the same rules (its own
  "Electronically Signed By", at least 20 words), and only if the report shows this patient's MRN
  and this case's date. The report is read in memory, never saved.
- **Close Unclosed Cases (N)** (Records, beside Auto-close; rest the mouse on it to see what the
  open cases are waiting for, by reason): the cases a run left open because
  closing failed with an error, because no signed op note was found, or because SIS refused (for
  example "phase times not all filled: 2 of 6 empty", naming the empty slots when SIS's table
  has headings). Only a plain error is retried by itself at the end of the run: when SIS said
  why, the same answer would come back. It opens a checklist,
  all ticked. Untick any case that should stay open, then **Close ticked cases**. The box at the
  end lists each case still open, with why. When the list
  has cases left open for different reasons, **Tick only:** ticks just the cases with one reason
  (for example only those waiting for an op note). Each case's **SIS** button opens that patient
  in Chrome to look first (the chart only). **Delete** takes a case off the list at once without
  closing it, for one that will never have an op note: nothing changes in SIS, and **Undo delete**
  puts it back while the window is open. **Also accept op notes that aren't signed** closes cases
  whose op note has text (at least 20 words) but no signature, whether or not the Physician section
  is signed. It is off each time the window opens, applies to that pass only, and the log says "NOT
  signed … accepted". A run never does this by itself. A deleted case comes back only if a later run works on it
  and leaves it open again. **Copy MRNs** copies the ticked cases' MRNs,
  comma-separated, to look them up in SIS. A case left
  open for its op note is checked again first (a Signed Op Note attachment, or a signed note with
  content in Physician → Op Notes) and stays in the list if there is still none. Each case is opened by
  MRN and closed with the same rules as a run: Override only when all phase times are filled, and a case with unsigned
  Specimen Results stays open. Closed cases leave the list, and so does a case a later run
  closes. The list holds every case any run or session left open, oldest first, and grows run
  after run. It is kept in `app/data/unclosed_cases.json`, apart from the upload history, so it
  survives a restart and **Clear History doesn't touch it**. Stop
  works as in a run. When a run leaves cases open, its results window offers the same button.

### Settings (⚙ Settings)

A separate window, since these rarely change. It opens next to the main window and never takes
space from the log. Close it with **Close**, the X, or Escape:

- **SIS Complete URL** (filled in from `app/data/site.json`; a change you make here is remembered)
  and **Tesseract Path** (if it's wrong, the program looks for Tesseract in the usual places and
  corrects it by itself).
- **Test Mode:** processes only one patient (Records) or file (Pathology): the first one not
  uploaded yet, so each test run tries the next one. Useful after a change. While it's on, the main
  window shows **"⚠ Test Mode is ON"** next to the Settings button, so it can't be left on unseen.
  It is always off when the program starts.
- **Input Test:** opens the manual-entry box with a sample, to try it out.
- **Pause between patients:** 0 by default. Raise it only to watch the run more slowly. It is
  remembered between sessions.
- **SIS check:** on by default. Check Files looks every patient up in SIS (nothing is uploaded),
  so a wrong name or MRN is asked about before the run. Untick it to skip that step; the run
  still finds each patient as it goes. It is remembered between sessions.
- **Windows 11 look:** on by default. Rounded buttons and fields, Windows 11 checkboxes and the
  Windows 11 font (the Sun Valley theme, package sv-ttk), at Windows' usual text size, so the
  window holds as much as the plain look. It adds about half a second when the program opens and
  nothing to a run. Untick it for the plain look; the change
  shows the next time the program opens. If sv-ttk isn't installed, the program uses the plain look
  and says so in the log (run `Setup/setup.bat`).
- **Troubleshooting Guide:** in construction. The program now catches most problems itself
  (Check Files, the SIS check, retries, the results window).

### Buttons

- **▶ Start Processing** (big green): runs Check Files first if needed, then the run. It turns
  grey while a run or Check Files is going.
- **Stop** (red while it can be used): stops after the current patient. Also stops a Check Files
  scan.
- **Clear History…** (beside Open Browser): forgets which files were already uploaded, so they
  would be uploaded again, and **what earlier Check Files found** (MRNs, names, dates, what you
  typed, the SIS checks), so the next Check Files reads every scan and asks again. It asks first
  and says how many files it would forget. The duplicate
  guard still skips files that are already attached to the case. It doesn't touch the list of
  unclosed cases: Close Unclosed Cases still lists all of them. It waits until a run or Check
  Files has finished. The old history is kept as `app/data/processed_files.json.cleared-<date>`
  (the 3 newest copies): to undo a clear, close the program and rename that copy back to
  `processed_files.json`.
- **Open Browser:** reopens the program's Chrome window (if it is already open, it says so instead
  of starting a second one). Start Processing also reopens Chrome by itself when its window was
  closed. If a Chrome window from an earlier session still has the program's profile when the
  program opens, the browser opens by itself as soon as that window is closed.
- **Signed out mid-run:** if SIS signs you out during a run, the run waits and asks you to sign in
  again, then goes on (the failed patient is retried automatically). If Chrome itself is closed
  during a run, the run stops and nothing not yet uploaded is marked done. The same holds during
  Check Files' SIS check: when signed out it asks you to sign in again, and when Chrome is closed
  it stops looking patients up at once (the run checks them as it goes).
- **Keyboard shortcuts:** F5 runs Check Files and Ctrl+Enter starts processing, when that
  button can be clicked. Resting the mouse on either button shows its shortcut.
- **Find in the log (Ctrl+F):** a find bar opens under the log. Every match is marked, starting
  at the newest. **Enter** goes to the next one and **Shift+Enter** to the one before, with a
  count like "3 of 12". **Escape** closes it. Handy for an MRN, a file name, or "✗".
- **Copy OCR Debug:** copies the OCR debug report, to paste into the chat with Claude when the
  OCR misreads something. For every scanned file it shows what the OCR read, every correction
  (what you typed in Check Files, Check in SIS or a retry, or the spelling SIS found), and the
  answer that finally uploaded. Files that need a look come first, each naming the part that was
  wrong (for example the first name or the DOB). Files read right get one line each. The report
  is saved after Check Files and updated after the run.
- **It never uploads to a case it isn't sure of.** If the date on the scan doesn't match a case,
  or more than one patient fits, it stops and asks.
- **It never uploads the same file twice** to a case that already has it.
- **It works out a few things itself** when only one answer is possible:
  - a Pathology report with no readable date (the most recent case that took place; the Received
    date is never used);
  - a first name the scan garbled, found by last name + exact DOB;
  - a last name of several words printed as one, or written with a hyphen in SIS, found by its
    first words (the whole last name, the DOB and a close first name must match);
  - a middle initial printed against the first name;
  - SIS pop-up announcements (WalkMe) that cover the page;
  - other SIS pop-up windows left over the page, which would take every click: closed with their
    own X (or Escape), never with one of their buttons. The log names each one it closed.
- **It does not guess between patients.** Two possible matches always means a question for you.
- **The log shows what SIS found:** after each patient search, one `Result:` line per row SIS
  returned (up to 8).

### One copy at a time

Only one copy of the program runs. Starting it again (for example by double-clicking the
shortcut twice) brings the open window to the front instead. Two copies would share the
upload history, so a run in the second could upload what the first had just uploaded.

### Leaving it to run

- Windows won't go to sleep while a run or Check Files is going. The screen may still turn off
  or lock, and the run carries on. Once it ends, Windows sleeps as usual.
- When the program needs an answer, its window comes back to the front and its taskbar button
  flashes, even when it was minimized.
- **The taskbar button shows how far the run has got**, so you can see it from any program:
  it fills green as patients are done, turns yellow while the program waits for you (sign-in, a
  question in the retries, or a stopped run), and ends full green ("Finished ✓") or red (files
  need a look in the results window). The window title says the same in words ("7/20").

## Files and folders

| Path | What it is | In git? |
|---|---|---|
| `Medical Records Uploader.lnk` | The shortcut that starts the program (made by `Setup/make_shortcut.bat`) | **no** (paths are for this computer) |
| `app/medical_records_uploader.py` | Starts the program (the one file every launcher runs) | yes |
| `app/uploader/` | The program's code, in parts (see For developers) | yes |
| `app/site.example.json` | The format of `site.json`, with made-up values | yes |
| `requirements.txt` | The Python packages and their tested versions | yes |
| `Setup/setup.bat` | Installs the packages in `requirements.txt` | yes |
| `Setup/make_shortcut.bat` | Creates or repairs the shortcut | yes |
| `Setup/Release-*.zip` | Poppler for Windows; the program unpacks it into `app/poppler/` | **no** (in the release zip) |
| `app/poppler/` | The program's own Poppler, unpacked from `Setup/` on first start | **no** |
| `tests/` | Automated tests (made-up data only) and the OCR replay tool | yes |
| `app/data/` | **Everything the program writes while it runs.** All of it may contain patient information | **no** |
| `app/data/site.json` | This center's SIS web address and ordering physicians | **no** |
| `app/data/logs/` | One log each time the program is opened (those that recorded a run or Check Files are kept for the 3 most recent days with work, at most 30; those that recorded nothing are deleted), failure screenshots (30 days), `startup_error.txt` | **no** |
| `app/data/ocr_debug.txt` | The OCR debug report: what was read, every correction, what uploaded | **no** |
| `app/data/ocr_replay/` | Saved OCR text of past reports, for the replay check (newest 500) | **no** |
| `app/data/processed_files.json` | Which files were already uploaded | **no** |
| `app/data/check_results.json` | What Check Files found for each scan (MRN or name + DOB, dates, what you typed, the SIS check), kept until Clear History | **no** |
| `app/data/session_data.txt`, `app/data/window_config.json` | Session notes, window size and options | **no** |

## Patient privacy

Logs, screenshots, OCR files and history all contain patient information. They all live in
`app/data/` and stay on this computer: back up, wipe or check that one folder. The `.gitignore` is an allow-list: git ignores every file it doesn't name, so new kinds
of patient files can't be committed by accident. Code, comments, tests and commit messages use
made-up names and numbers only, even though the GitHub repository is private.

## For developers

- **Privacy guard:** `python tests/privacy_guard.py` checks every file in the repository for this
  center's details from `app/data/site.json`: the SIS web address and account name, each ordering
  physician's name (in any order) and the `private_words`. It prints only the file, line and kind
  of detail, never the detail itself. Run `python tests/privacy_guard.py --install-hooks` once per
  copy of the repository: after that every commit is checked, both its files and its message, and
  a commit containing one of these details is stopped. The test run includes the same check.
- **Run all tests:** `python tests/run_all.py` (or name the files to run just those; parts can
  run side by side). The tests use fake SIS pages and made-up patients.
  If `app/data/ocr_replay` has saved reports, they are replayed too.
- **Replay past reports after changing the OCR code:** `python tests/replay_ocr.py`. It rereads
  every saved report with the current code, using the recorded OCR text (no scans or Tesseract
  needed), and lists each one as fixed, broke, changed or partial. Any "broke" fails the test run.
- **Where the code is.** `app/medical_records_uploader.py` only starts the program. The code is in
  `app/uploader/`, one file per area; they all build one class, `MedicalRecordsUploader`, so it is
  still one program in one window:

  | File | What it does |
  |---|---|
  | `app.py` | Startup, Start/Stop, run state, the F6/F10 keys. Puts the parts together |
  | `gui.py` | The window, the log, dialogs, the results window, progress |
  | `settings.py` | Upload history and remembered settings |
  | `reading.py` | Reading names, birth dates, MRNs, chart IDs and dates from OCR text |
  | `ocr.py` | Running Tesseract on a scan, OCR debug, the replay recording |
  | `poppler.py` | The program's own Poppler: unpacks `Setup/Release-*.zip`, finds `pdftoppm` |
  | `check_files.py` | Check Files, including the SIS look-up |
  | `browser.py` | Chrome and SIS: pop-ups, WalkMe, patient search |
  | `cases.py` | Finding the case by date (or without one), signing / closing |
  | `attachments.py` | Uploading files, the attachment list, Specimen Results, Reviewed |
  | `records.py`, `pathology.py` | The two modes' runs |
  | `shared.py` | Imports, constants and the data folder, shared by all parts |
  | `local_config.py` | Reads `app/data/site.json` (SIS address, ordering physicians) |
- **History:** one commit per change, described in [CHANGELOG.md](CHANGELOG.md).
- `app/launch.bat` also starts the program, but through the Windows `pythonw` alias. The shortcut is
  preferred.
