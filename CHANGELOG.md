# Changelog

One entry per commit, newest first. Each heading is the commit's title, so the same change can be
found in the GitHub history (or `git log`) and looked up or undone on its own. The short commit ID
after the date is added with the next commit.

## Last names printed as one word are found in SIS
2026-12-22

- **What happened (12-22):** a report printed a last name of four words as one ("DeLosSantosRivera",
  made-up example). SIS lists it with spaces and a hyphen, so neither search found the patient.
- A last name with three or more capitalized parts is now split into words. McDonald, DeLeon and
  the like are left alone.
- When the whole last name shows nobody, its first words are searched too ("De Los Santos", then
  "De Los"), since SIS may write a hyphen where the report doesn't. The patient is picked only if
  the whole last name (letters only), the DOB and a close first name all match, and only one fits.

## A blood test form's collection date is no longer read as the birth date
2026-12-22 · `2f59025`

- **What happened (12-22):** on a lab's blood test form, the patient was searched with the
  collection date as the DOB, and SIS found nobody. The street ended in "CT" and the next heading
  began with "DATE"; "CT DATE" was accepted as a garbled "Birth Date".
- **The DOB is now read from the form's own heading** ("DOB AGE SEX CHART NO. SAMPLE NO."), beside
  or right under it, even when the word DOB can't be read.
- A date of the last two years is never a DOB when the birth label itself wasn't readable.
- A lab's normal range such as "8.4-10.2" is no longer taken for a date.
- The lab's logo, misread as a "last, first" in small letters, is no longer taken for the patient.
- Checked on all 328 saved reports: this one now reads right, the other 327 read as before.

## Close Unclosed Cases can accept op notes that aren't signed
2026-12-18 · `e10aa97`

- **Why:** on 12-18, 9 open cases had an op note with text but no signature on the note itself
  (SIS prints "Electronically Signed By: -"). You decided such cases may be closed.
- **New tick box in the window: "Also accept op notes that aren't signed".** Ticked, an op note
  with at least 20 words counts without a signature, in the signed Physician report or in
  Physician → Op Notes. A blank or missing note still leaves the case open, and so does a report
  that isn't this patient's and this case's.
- It is off each time the window opens and applies to that pass only. A Records run still closes a
  case only on a signed op note.
- The log says so for each case: "Op note in SIS: NOT signed, N words … accepted".
- SIS's own checks at closing (phase times, Specimen Results) apply as before.

## The signed Physician report test also runs on a new copy of the program
2026-12-18 · `1579287`

- Tests only; the program is unchanged. The release check runs every test in the unzipped package,
  where Poppler is still a zip in Setup. The new test expected it already unpacked and failed
  there. It now gets Poppler the way the program does at its start.

## Close Unclosed Cases has a Delete button on each case
2026-12-17 · `7034337`

- **For cases that will never have an op note:** each row now has **Delete**, beside SIS. It takes
  the case off the list at once, without closing it; nothing changes in SIS. Until now a case left
  the list only by being closed, so these were checked again every time.
- **Undo delete** puts the last deleted case back where it was, as many times as needed, while the
  window is open.
- Delete counts even if the window is then cancelled. The log says "deleted from the list (not
  closed in SIS)". If the list file can't be changed, a box says so and the case stays.
- A deleted case comes back only if a later run works on it and leaves it open again.
- The window is wider, so each row still fits with the new button.

## Op notes are found when the whole Physician section is signed
2026-12-17 · `633c5b9`

- **What was wrong:** once the whole Physician section is signed, SIS replaces its form links
  (Orders, Op Notes, H & P) with one "Signed" link. The program looked only for the Op Notes link,
  logged "no Physician → Op Notes on this case's page" and left the case open, though its op
  note was there and signed. On 12-17, 7 of 14 open cases gave that message.
- **Now** the program opens the signed section's printed report (a PDF SIS shows in the page) and
  reads the op note there. It counts only if:
  - the report shows this patient's MRN and this case's date;
  - the op note has its own "Electronically Signed By:" with a name and a date (the orders' or
    H & P's signature doesn't count for it);
  - it has at least 20 words of content, as in the Op Notes form.
  A report that doesn't load or can't be read is "can't tell": the case stays open, listed as "the
  op note couldn't be read in SIS", and Close Unclosed Cases looks again.
- **Op Notes is called empty only after its list stayed empty for 2.5 s** (was 0.6 s), in case SIS
  is still filling it.
- Tests: `tests/test_signed_physician.py` (made-up reports in headless Chrome); `run_all.py` can be
  given file names, so the suite can run in parts side by side.

## An SIS window left open over the page no longer fails every patient after it
2026-12-17 · `c2bca33`

- **What happened (12-17, Records run of 41):** after patient 14, SIS's Add Attachment window stayed
  open (a slow save) and ignored Cancel. It covered the search box, and patients 15 to 41 all
  failed at their first step ("element click intercepted"), retries included. The old cleanup
  found nothing it recognised and said nothing.
- **Now, when the search box is covered,** the program lets a save in the window finish (up to
  20 s), clicks the window's Cancel and then its X, and checks the window is really gone; if it
  is still open, the page is reloaded. What it did is logged each time. It never clicks Sign,
  Yes or Override.
- Tests: `tests/test_covered_search.py` (headless Chrome): Cancel works, Cancel ignored (page
  reloaded), still saving (let finish), nothing open.

## Close Unclosed Cases says clearly what happened to each case
2026-12-17 · `323e71a`

- **Each case's heading marks its reason as the earlier one** ("left open earlier: …"), and each
  case ends with its own result: "→ Closed — taken off the list" or "→ Still open: …
  (stays on the list)".
- Before, a case that turned out to be signed already (closed by hand in SIS) still began with
  "could not close", which read as if it was still open.

## Phase times are read correctly while a case's panel is still opening
2026-12-17 · `f3dea03`

- **A case with all its phase times filled in is no longer read as "Phase times incomplete"**
  when its panel hadn't finished opening. Each time was read as shown on screen (Selenium's
  `.text`), which is blank until the panel is open; now it is read from the page
  (`textContent`). Seen on 3 of 72 cases over two days (all with no gap named). Such a case
  didn't get Override on a validation error and stayed open.
- Tests: the log's find bar is tested with the real keys when the window has the keyboard, and
  through the same handlers when Windows has given it to another program, so working beside
  the tests no longer fails them.

## The taskbar button shows how far the run has got
2026-12-17 · `9c6afcd`

- **The program's taskbar button fills green as patients are done**, so a run can be followed from
  any program.
- **It turns yellow while the program waits for you** (sign-in, a question in the retries, or a
  stopped run), and ends full green ("Finished ✓") or red when files need a look in the results
  window.
- It is worked out from the same progress text as the window title ("7/20"), through Windows'
  own taskbar progress (ITaskbarList3, called with ctypes). If Windows refuses, one line goes to
  the log file and the button stays plain.

## Check Files says how long the run will take
2026-12-17 · `c5275fc`

- **When Check Files finishes, the log and the status beside Check Files give an estimate** of
  the run's length (for example "~25 min") for the patients or reports still to upload.
- **It comes from your recent runs on this computer:** each run's time per patient (Records) or
  per report (Pathology) is remembered in the settings file, the newest run counting most
  (60 %). Runs of one patient and clock jumps are left out.
- **The progress bar's countdown starts from that pace** instead of a fixed 30 s per patient.

## Window and start-up fixes from a review: Input Test never drives Chrome during a run, and more
2026-12-17 · `da830e7`

A code review of the window and start-up code (`gui.py`, `app.py`) found these. Each is fixed and
tested.

- **Input Test (in Settings) no longer drives Chrome while a run or Check Files is using it.** It
  could open another patient's chart in the middle of an upload.
- **Check Files can't be started during a run**, by the button or F5, even after a late "Check
  Files finished" update turned the button back on. It would have reset what the run was using.
- **A message box that opens during a run no longer freezes the log** and the run's other window
  updates until it's closed: the next pass of the update loop is booked before the calls run.
- **A window update that fails is written to the log file with its traceback**, instead of one
  short line.
- **The log of a session that ended in an error is kept** even when no run or Check Files
  happened (the newest such log only), so a failed start can still be looked at.
- **The time-left countdown no longer overwrites a fresh estimate** with the old one.
- **A case is never closed with a placeholder ("--", "N/A") where its date should be.**
- Left as it is: the F10 delete shortcut (switched off in the code).

## Upload and settings fixes from a review: a slow SIS list never causes a second upload, and more
2026-12-17 · `a02726e`

A code review of the upload checks and saved lists (`attachments.py`, `settings.py`) found these.
Each is fixed and tested.

- **Records uploads:**
  - **a retry no longer uploads a file twice when SIS was slow to list it.** If Done was clicked
    but the new row hadn't shown, the retry counts that type's rows again first; the file is
    uploaded again only if it still isn't there;
  - **an older row of the same type no longer confirms an upload** when the attachment list
    hadn't finished loading: the list read just before (settled) is used as "before";
  - **an empty attachment list must stay empty for 1 s** before it counts as empty, so files
    already on a case are recognised.
- **Pathology's Reviewed click:**
  - hidden Reviewed buttons no longer count;
  - when the same report is listed twice, one of its own rows is used, never another
    report's;
  - a list redrawn during the click is looked at again instead of failing.
- **The list of unclosed cases is never reset by a file that's locked for a moment** (Windows or
  an antivirus scan). Before, it was taken for a broken file, moved aside, and the list started
  over. Now a locked file is read again; if it still can't be, the change is skipped rather than
  saving a list without the other cases.
- **Clear History that fails** no longer leaves the history empty in memory, so the next upload
  can't save a history of one file over the real one.
- **Scans added while the folder couldn't be read** (a network drive dropping for a moment) are
  still noticed.
- **Settings that can't be saved are said once in the log** instead of being lost silently.

## Scan reading fixes from a review: reports read at once keep their own details, and more
2026-12-17 · `b3edbe0`

A code review of the scan reading (`ocr.py`, `reading.py`) found these. Each is fixed and tested.
All 137 saved readings (OCR replay) still come out exactly the same.

- **Two reports read at the same time no longer mix up their referring doctors.** Check Files
  reads 3 scans at once, and they shared one list of the report's referring doctors. One
  report's doctors could make another report's patient lose a first-name word, or keep a
  doctor's surname in it. Each reading thread now has its own list.
- **MRN reading:**
  - a "1" that OCR reads as "!" is read as a 1, instead of being dropped (one digit short);
  - a ZIP code or other number on the line under a printed MRN no longer ties with a 6-digit
    MRN, which made it "unclear". The next line is looked at only when the label line has no
    number.
- **"Rpt Date", "Svc Date", "Adm Date" and similar short labels are no longer taken for a garbled
  "Birth Date"** when the real birth label can't be read.
- **An MRN read on the top half of a facesheet is kept** when the whole-page read loses it. The
  date still comes from the whole page.
- **The OCR debug report:**
  - it shows the text that was actually used, not a second (despeckled) read that was thrown
    away; the date fallback searches that text too;
  - a 2-page report's text is trimmed like a 1-page one, instead of page 2 being added whole;
  - Copy OCR debug no longer fails while Check Files is reading.
- **A run no longer reads the mode from the window** to save its OCR replay records.

## Browser and case fixes from a review: a search clicks only the patient searched, and more
2026-12-17 · `ff134e6`

A code review of the SIS search and case code (`browser.py`, `cases.py`) found these. Each is
fixed and tested.

- **A search that shows several patients clicks only the one searched for.**
  - Name + DOB search: the row must have the same DOB, the same last name and a close spelling
    of the first name. Before, a row matched on the DOB alone, so another patient born the same
    day (a twin, say) could be opened when the patient searched wasn't in SIS.
  - MRN or ID search: the number must appear whole in the row, never as part of a longer number
    or digits running across the MRN and the DOB.
- **A case is never closed without knowing its date.** This mainly affects the F6 shortcut on a
  page whose DOS can't be read. Before, it clicked the first sign icon on the page, which can
  reopen a signed case or close another one. When the case is found, only that case's own sign
  icon is used.
- **Override needs this case's own phase times.** A case table showing only some of its times no
  longer borrows other cases' times from the page.
- **Two cases on the same date, no printed date of service:** the files and the close now go to
  the same case (the one the close step finds by that date).
- **Pathology's nearest-case fallback never uses a case booked after today.**
- **A second signed op note whose text never loads** now reads "can't tell" instead of "blank", so
  the case's reason on the unclosed list is right.
- **Smaller fixes:**
  - a case panel still closing is no longer taken for open;
  - a page redraw while closing a case no longer fails the close;
  - after signing back in during Check Files, the log no longer says "the run goes on".

## Check Files fixes from a review: a typed MRN is never swapped in any SIS pass, and more
2026-12-17 · `eadc21c`

A code review of Check Files (`check_files.py`) found these. Each is fixed and tested.

- **An MRN you typed is never swapped, in every SIS pass.** Before, only the "Check in SIS"
  question kept it as typed. In the first pass and the automatic recheck, an MRN you typed for an
  unreadable facesheet could still be swapped. That happened when SIS showed nobody for a moment
  and the facesheet's name and DOB matched another patient.
- **Typed answers are remembered as typed.** This covers both MRNs typed in the "Check in SIS"
  question and MRNs typed in an earlier Check Files, so a later Check Files never swaps them
  either.
- **Clearer reason when the name and DOB lookup finds the patient but there's still a problem.**
  The question now says so (for example, "SIS has the facesheet's name and DOB as MRN …, but: no
  case dated …"). Before, it only said the MRN was wrong.
- **Stop in Check Files keeps what was read so far.** Before, Stop at a question threw away every
  scan read in that Check Files, and the next one read them all again.
- **Remembered results on a drive that isn't connected now** (a network or USB drive) are kept for
  60 days instead of being deleted at the next Check Files.
- **The background pre-read is used even when the Tesseract path in Settings has a stray space or
  quotes.** Before, Check Files read every scan a second time.

## Pathology run fixes from a review: an older report is never marked Reviewed, and more
2026-12-17 · `d0b95d5`

A code review of the Pathology run (`pathology.py`) found these. Each is fixed and tested.

- **An older report is never marked Reviewed in place of the new one.** After Done, the program
  waits for one more Reviewed button to appear. If none appears, it now clicks Reviewed only on a
  row that names the file. Before, it clicked the last button on the page. When that was the only
  one, it belonged to an older unreviewed report.
- **A report that never reached the chart isn't treated as uploaded.** If no new Reviewed button
  appeared, a retry first counts the buttons again:
  - one more than before: the report landed, and Reviewed is clicked;
  - otherwise: the report is uploaded again, instead of the retry clicking Reviewed on a report
    that isn't there (and the file being marked done).
- **The results window now has a "Check chart" row** when an earlier attempt also put a report in
  another patient's chart (you retyped the search). Before, only one log line said so.
- **Results window fixes:**
  - **"Check case" rows:** no longer shown for a file you skipped in a retry box (that report was
    never attached).
  - **Files left out in Check Files:** now listed as "Left out" (offered again next run), not
    "Skipped by you, marked processed during retry".
  - **Stop in the question about a file:** the file now counts as not reached, instead of being in
    no count at all.
- **Chrome closed during the retry questions (both modes)** now stops the run, as it does
  elsewhere. Being signed out of SIS waits for you to sign in again. Before, the same question
  came back after every failed try.
- **Stop in a Pathology retry question reports the search you typed last.**

## Records run fixes from a review: the DOB check stays on through retries, and more
2026-12-17 · `2cd9a19`

A code review of the Records run (`records.py`) found these. Each is fixed and tested.

- **The facesheet DOB check is lifted only after a DOB refusal you were shown.** Before, answering
  any retry question turned it off for that scan. If the first tries failed for another reason
  (SIS slow), clicking Retry could then open a misread MRN's chart without the DOB check. Now:
  - the check is lifted only when that patient was refused for a different DOB and you then
    answered the question;
  - Skip and Stop never lift it.
- **A DOB refusal isn't retried automatically.** The same MRN would be refused again, so the
  patient goes straight to the question, saving a full SIS search each.
- **A Records folder whose file count isn't a multiple of 3, which you chose to go on with:**
  - the scans after the last full group of 3 aren't treated as a patient: no "Patient 3/2",
    no negative "Not reached";
  - the summary names them ("Not uploaded: 1 scan(s) left over after the last group of 3: …").
- **With no printed date of service, a case booked for later is never used.** The newest case
  not after today is used, and the log says when later ones were left out.
- **A retry whose three files are all on the case already doesn't un-sign the department.**
  Before, a retry after a failed close would leave the department unsigned when Auto-close was
  off.
- **Stop in a retry question reports the MRN last tried** (the one you typed), not the MRN the
  scan gave.
- Checked and kept as is: a case SIS won't close for unsigned Specimen Results stays off the
  Close Unclosed Cases list on purpose, since SIS would refuse it again.

## Fixes from a review of today's changes: an MRN you type is never swapped, and more
2026-12-17 · `38c6223`

A code review of today's changes found these. Each is fixed and tested.

- **An MRN you type in "Check in SIS" is used as typed.** If it found nobody, the new name and
  DOB lookup could replace it with another patient's MRN without asking. Now what you type is
  checked as typed, and never swapped.
- **The name and DOB lookup obeys Stop and the SIS check setting.** Stop now stops it between
  patients; before, it went on for up to about 20 s per patient. With the SIS check turned off in
  Settings, it no longer searches SIS.
- **The facesheet DOB is used only when the page agrees on it.** If two DOB labels on a page give
  different dates (a guarantor's or an insured's DOB), no DOB is taken and the DOB check is
  skipped, instead of a right MRN being refused. On all 68 saved real facesheets the stricter
  rule gives the same DOB as before, matching SIS.
- **The question boxes fit a small screen.** On a 1366×768 laptop the scan picture could push
  OK, Skip and Stop off the bottom. The picture now gets only the room the rest leaves: smaller
  on a short screen, left out when there's too little room.
- **A facesheet remembered from an earlier Check Files keeps its name and DOB,** so the lookup
  by name works for it too.
- **A start-up error with python.exe in a console window shows the box again.** A console window
  closes when the program ends, so the message would have flashed past. The box is now skipped
  only when the output goes to a pipe or file (scripts, tests).
- **Pathology reads let go of their page images (about 25 MB) when they end,** as facesheet
  reads already did.
- **A Chrome start-up timeout says "Chrome didn't answer in time",** not "SIS didn't answer in
  time".
- **History note wording:** a Records MRN replaced by the name lookup is noted as "MRN … was not
  this patient". It no longer says "found nobody", which was wrong when the cause was a
  different DOB.

## Shortcuts: F5 runs Check Files, Ctrl+Enter starts processing
2026-12-17 · `5839071`

- **F5** clicks Check Files and **Ctrl+Enter** clicks Start Processing.
- They work in the main window only, so a question box keeps its own Enter, and only when that
  button can be clicked, so they do nothing during a run.
- Resting the mouse on either button shows its shortcut.
- Test: in the real window, both keys click their buttons, and do nothing while the buttons
  are off.

## The MRN and name/DOB questions show a picture of the top of the scan
2026-12-17 · `f93181d`

- When a scan couldn't be read, the question showed the raw OCR text and an "Open File" button.
  To see the real MRN or name, you opened the PDF in Chrome and came back.
- Now both questions show the top 42% of the scan's first page, where the MRN, name, DOB and
  dates are, drawn about 0.4 s after the question opens:
  - Records' "MRN Not Found";
  - Pathology's "Name / DOB Not Found".
- The raw OCR text box is shorter when the picture is shown. The box is never taller than the
  screen. "Open File" is still there for the rest of the scan.
- No file, or no Poppler: the question looks as before.
- Tests (real Poppler, made-up scan): the picture is the top of the page, 740 pixels wide, and
  both questions show it. A missing file gives no picture.

## Tests: a test that passes on a second try says which error stopped the first
2026-12-17 · `328d51f`

- `run_all.py` runs a failing test file once more, since a busy computer can push a timing
  test over its limit. When the first run stopped on an error, not a failed check, it only said
  "an error". It now shows the error's last line, so a rare failure can be traced.
- This happened once today in `test_case_summary_wait.py`. It didn't happen again in six runs
  of that test on its own.

## What's new is listed in the log when the program opens after an update
2026-12-17 · `8c82e25`

- You update by closing and reopening the program, but nothing said what had changed.
- Now, when it opens, the log lists the changes since you last opened it: newest first, at most
  8, then "… and N more" pointing to `CHANGELOG.md`.
  - Entries that change nothing you see ("Tests:", "Code:") are left out.
  - The newest entry is remembered with the window settings, so each change is listed once.
- The first time, nothing is listed. Nothing is listed either if the remembered entry is no
  longer in the changelog, so you never get a flood of old changes.
- Test: a made-up changelog gives the right entries, in order, capped at 8, and is remembered.

## Tests: made-up facesheets are read end to end with the real Tesseract and Poppler
2026-12-17 · `07418bd`

- The scanning tests used fakes or recorded readings, so nothing ran a PDF through the real
  tools: rendering, the top half first, the whole page when needed, then the MRN, date, DOB and
  name.
- New `tests/test_real_ocr.py` writes two made-up facesheets as PDFs and reads them:
  - the usual layout gives the MRN, date of service, DOB and name ("LAST, FIRST M.");
  - one with its patient lines in the bottom half shows the whole page is read when the top
    half has no MRN.
- On a computer without Tesseract or the program's Poppler, the test is skipped.
- Also checked once by hand in the real window, in a copy of the program with made-up scans.
  The status read "Reading 4/4 · about 5 s left", then "✓ 4/4 MRNs ready".

## Code: four functions nothing called are removed
2026-12-17 · `a182cc9`

- `_clear_log`, `_eta_str` (an old ETA format; the run's countdown has its own),
  `close_browser` and `start_path_processing` (an old Pathology start; Start Processing goes
  through the shared run start) were left over from earlier versions. Nothing in the program
  or the tests used them. 26 lines removed; no change in what the program does.

## Check Files shows where it is: "Reading 7/20 · about 40 s left"
2026-12-17 · `a6038d7`

- While Check Files worked, the status beside the button said "Scanning…" until the end. To see
  how far along it was, you had to watch the log.
- Now it shows the step it's on:
  - **Reading N/M**, plus the time left once two files are read. The time comes from the pace so
    far, with the files read at once counted in.
  - **Checking in SIS N/M** while patients are looked up.
  - **Waiting for your answer…** while a question is open, whether about an MRN it couldn't read
    or one SIS didn't confirm.
- The result replaces it at the end, as before.
- Tests: a whole Check Files run shows reading, the SIS check, a question, then the result, in
  that order. The time left is checked for none-yet, seconds, minutes and done.

## Records: the facesheet name is read with a middle initial too (68 of 68)
2026-12-17 · `4827b0a`

- The facesheet name added two changes ago (for finding an MRN in SIS by name and DOB) was not
  read when the name had a middle initial with a period ("Name: LAST, FIRST M. Sex: …"). That
  was 6 of the 68 saved facesheets.
- The period is now allowed and dropped ("First M"), the way searches are typed.
- On all 68 saved real facesheets, the name read now matches that patient's SIS row by the same
  rule the program uses to pick a row (same last name, close first name).

## Log: a wait that ran out says "SIS didn't answer in time", not "Message: None"
2026-12-17 · `9c8e0b4`

- When Selenium gives up waiting for something on the SIS page, its error has no message, so
  several log lines and questions read "Message: None", "Message:" or "Message: Message:".
- One shared helper now gives the detail without Selenium's "Message:" prefix. A wait that ran
  out reads "SIS didn't answer in time". It is used by:
  - opening the browser;
  - the run's upload timeout and Pathology's timeout detail;
  - closing a case (Close Unclosed Cases, and the close retry);
  - the case-signed check;
  - Check Files' SIS check ("Could not check (…)"), including what you're asked.
- "Close case timed out …" no longer ends in an empty "Detail: Message:". The step that timed
  out is the "Close case: clicking …" line just above it in the log.
- Test: three kinds of timeout give one clean line, keeping a real detail when Selenium gave one.

## Startup-error test cleans up after its console check too
2026-12-17 · `8f1b185`

- The test added in the last change wrote its made-up console error to the program's real
  `data/logs/startup_error.txt`, and its cleanup only knew the other made-up error, so the file
  stayed behind. It is now removed after either one.

## Started from a console, a fatal error is printed instead of waiting in a hidden box
2026-12-17 · `d601a53`

- The program's last-resort error handler shows a Windows message box. This matters under
  `pythonw` (the desktop shortcut and `launch.bat`), where there is no console.
- Started with `python.exe` (scripts, tests), that box waited unseen for a click, and the
  process hung with no output. It now prints the error to the console there. It is still saved
  in `data/logs/startup_error.txt`.
- The shortcut and `launch.bat` both use `pythonw`, so what you see doesn't change.
- Test: with no console, the box is still shown; from a console, the error is printed and no
  box is shown.

## Records: an MRN the scan didn't give, or got wrong, is found in SIS by name and DOB
2026-12-17 · `92743c4`

- **Automatic correction instead of a question.** Before, when Check Files couldn't read a
  facesheet's MRN, it asked you to type it (twice in yesterday's logs). When the MRN found
  nobody in SIS, or (since the last change) a patient with another DOB, the SIS check asked too.
- **Now** Check Files reads the patient's name from the facesheet as well. It is on the MRN
  line: "Name: LAST, FIRST … Sex: … MRN: …". Before asking, it searches SIS by
  "Last, First DOB":
  - The MRN is used only when exactly **one** patient has that last name, a close first name,
    and the **exact** DOB, and that MRN then passes the same SIS check as any other: the chart
    opens with that MRN, and the case on the date is there.
  - Two such patients, or none, or no case on the date: you're asked, as before.
  - The log says what happened ("MRN not readable on the scan; SIS has one patient with its
    name and DOB — MRN …"), and the OCR debug report keeps the story.
- **Measured on 68 saved real facesheets:** the name read matched SIS's spelling on 62. The
  other 6 gave no name (then nothing changes), and none was read wrong.
- Tests: the made-up SIS page finds the MRN by name and DOB, corrects an MRN that finds nobody,
  and corrects one that belongs to another patient. It doesn't guess between two patients with
  the same name and DOB, and doesn't use a match without the case. A whole Check Files run with
  an unreadable MRN asks nothing. The name reader is checked on made-up lines.

## Records: an MRN that belongs to another patient is caught by the facesheet's DOB
2026-12-17 · `866d5ab`

- **New safety check.** Records found the patient by the MRN read from the facesheet, and checked
  only that the chart opened carried that MRN. If a digit was misread into **another real
  patient's** MRN, the only guard left was that patient probably having no case on that date.
- **Now** the facesheet's DOB is read too, from the same line as the MRN. Before a chart is
  opened, it is compared with the birth date on the row SIS shows for that MRN. When they
  differ, the chart is not opened and nothing is uploaded. The message says "SIS's patient with
  MRN … was born …, but the facesheet says …. The MRN may be misread". This is checked during
  Check Files' SIS check (so you are asked before the run) and again in the run.
- **No false alarms on real data:** on all 68 saved real facesheets, the DOB read from the
  facesheet matched the DOB on that MRN's SIS row.
- **An MRN you type is trusted.** An MRN you typed or corrected isn't held to the facesheet's
  DOB, and neither is a patient you confirm again in "Check in SIS" or in the run's retry
  question. A misread DOB never blocks a right MRN for good.
- The DOB is remembered with the rest of what Check Files found, for the next Check Files.
- Tests on the made-up SIS page: a different birth date stops the upload and the chart stays
  closed; the same birth date uploads as usual; a typed MRN isn't checked; Check Files' SIS check
  reports it.

## Close Unclosed Cases button: hover to see what the open cases are waiting for
2026-12-17 · `c2c9bff`

- **New:** rest the mouse on **Close Unclosed Cases (N)** and a small note lists the open cases
  by reason, most first, for example "3 no op note attachment · 2 phase times not all filled".
  So you can tell whether trying again is worthwhile (an op note signed since) without opening
  the list. Similar reasons count as one, as in **Tick only:**. The note follows the list as it
  changes, and nothing shows when the list is empty.
- One shared `_reason_group` now does the grouping for both the note and **Tick only:**.
- A small hover-note helper (`_hover_tip`) for any button.
- Tests: the note's text (by reason, most first, grouped, empty list), and a real hover that
  shows the note, hides it on leaving, and shows nothing when there's nothing to say.

## Facesheets are read top half first: about 37% faster, same answers
2026-12-17 · `086e3d4`

- **Faster Check Files in Records.** A facesheet was read whole, though its MRN and Date of
  Service sit near the top: at 18–20% and 34–37% of the page height on all 68 saved real
  facesheets. Now the top half is read first. Tesseract takes about 0.95 s on it instead of
  1.7 s. When the MRN or the date isn't found there, the whole page is read as before (then the
  despeckled second look, as before), without rendering the PDF a second time.
- Measured on the 20 facesheets in the current folder: the same MRN and date as a full-page read
  on all 20, and 1.70 s per facesheet instead of 2.68 s.
- **The files-out-of-order check still works.** It recognised a facesheet by words on its lower
  half (insurance, guarantor, emergency contact), and none of them is in the top half. It now
  also knows the top half's demographic labels: 3 of ethnicity, religion, pronouns, marital,
  laterality. These were in the top half of all 88 facesheets checked, in no Pathology report,
  and in none of 40 insurance-card and medical-record scans (not one of the five appears there).
- A rendered page is kept only during one file's reading (keyed to the file's size and time, so
  a rescanned file is always read fresh), then let go.
- The OCR replay plays a top-half read back from a page saved whole (the lines inside the half),
  so all 137 saved reports are still checked: 137 the same.
- Tests: new `test_top_half_read.py` (top half only when enough, whole page when the MRN or the
  date is lower, the PDF rendered once, a changed file rendered again, the page-kind rule).
  `test_second_look.py` follows the new order of reads.

## Close Unclosed Cases: the box at the end lists each case still open, with why
2026-12-17 · `cee4069`

- **Before:** the box at the end of Close Unclosed Cases said only "N could not be closed (see the
  log)", so finding out which cases, and why, meant reading the log.
- **Now:** it lists each case still open: MRN, case date, and the reason (for example "Specimen
  Results not completed", "phase times not all filled: 2 of 6 empty", "no signed op note yet").
  It shows up to 10, then "… and N more". The log keeps a one-line summary.
- Also: an unused import removed from the Pathology last-name search (found by a static check).
- Tests: the box names the case still open and its reason, and the log line reads right.

## Closing a case waits for the chart's summary or its home button, whichever shows first
2026-12-16 · `4d71efb`

- **Fixed (closing a case opened from a search).** Close Unclosed Cases and the end-of-run close
  retry open the patient straight onto the chart's case summary, which has no home button.
  Since `4cedf91` the program looks for that. But it looked only once: if the summary was
  still being drawn at that moment, it went on to wait 8 s for a home button that never
  comes, and the case stayed open ("Close case timed out … a required button was not
  found"). Five closes failed this way today before `4cedf91`.
- Now it waits up to 8 s for whichever shows first: the home button (another page of the chart,
  as after uploading) or the summary's case panels. One page check per look instead of several.
- Tests: the made-up SIS page closes from the summary with no time-out; the fake page with the
  home button still closes as fast as before.

## The sign pop-up's text in the log no longer ends with its button labels
2026-12-16 · `b14e657`

- When closing a case brought up SIS's sign pop-up, the log quoted its text with the pop-up's
  own buttons run into the end, for example "…can be signed: Order Signature OverrideOK". The
  labels (Override, OK, Cancel, Close) at the end are now left off, so the line ends with
  SIS's message.
- Tests: three pop-up texts, with and without the labels.

## Close Unclosed Cases: an SIS button on each case, to look before closing
2026-12-16 · `f4ee50a`

- **New:** each case in the Close Unclosed Cases checklist has a small **SIS** button. It opens
  that patient's chart in the program's Chrome and brings Chrome forward, as Show in SIS does
  in the run results, so you can check a case before deciding to close it. Nothing else is
  clicked.
- Closing the ticked cases waits if an SIS button is still opening a chart, so Chrome is never
  driven twice at once.

## The last few error messages are short too: no Selenium backtrace in the log or in boxes
2026-12-16 · `29d4d1d`

- Finishes the earlier "quieter log" change. A few error lines still used the error's full
  text: a failed attachment upload, a failed Chrome start (shown in a box), Close Unclosed
  Cases stopping, and the run's "CRITICAL ERROR" (also a box). A Selenium error's full text
  carries Chrome's 25-line native backtrace. They now show the first line only.
- "CRITICAL ERROR" no longer dumps the whole Python traceback into the window's log. It shows
  "Where:" with this program's own lines, like other errors, and the full traceback goes to the
  log file only. Close Unclosed Cases and Check Files errors now show "Where:" too (Check Files
  showed only the message before).
- Tests: a Check Files failure logs its first line and "Where:", with the traceback in the file only.

## An error in a background task is logged and shown instead of vanishing
2026-12-16 · `114909b`

- **Fixed:** runs, Check Files and the reading of scans work in background threads. An error
  none of their own checks caught was printed to a console, and the program (started from the
  shortcut) has none. So it vanished: the work just stopped, with nothing in the log. Now it is
  logged ("ERROR in a background task (<which>): …") with the full details in the log file, and
  shown in the same "Something went wrong" box as an error in a button (at most one box every
  5 seconds).

## A case SIS keeps open for missing phase times says so, with how many are empty
2026-12-16 · `463667c`

- **Fixed: a case SIS kept open for a reason was listed as "could not close (error)".**
  - **Before:** when SIS refused to close a case because phase times were missing (or with its
    own message), the run knew why but didn't use it. The case went into Close Unclosed Cases
    as "could not close (error)", and the results said "Close case did not succeed". It was
    also retried at the end of the run, which can't help: the same answer comes back. Today's
    patient 2 was one of these.
  - **Now:**
    - The reason SIS gave is kept, in the list and in the results row ("Left open: …").
    - Phase times say how many slots are empty, for example "phase times not all filled: 2 of
      6 empty". When SIS's time table has column headings, the empty slots are named. When it
      has none, only the count is given, never a guess. The log line says the same.
    - Only a plain error (or SIS giving no message) is retried at the end of the run.
    - The automatic close retry keeps the list's reason up to date.
  - In Close Unclosed Cases, **Tick only:** groups reasons by their main part, so "…2 of 6
    empty" and "…1 of 6 empty" are one choice.
- Tests: on the made-up SIS page, all six slots empty gives "6 of 6 empty", with no retry and
  the reason in the results. One empty slot under a heading is named.

## Three leftover variables removed (found by a static check)
2026-12-16 · `c4db28a`

- Code only, no change in behavior. A static check of the whole program (pyflakes) found no
  undefined names. It found three variables that were set but never used, left over from
  earlier changes: in finding the Reviewed button, the last-name fallback search, and reading
  report dates. Each was checked to be leftover, not a missed use, then removed.

## Auto-close is ticked on a first start in Records too
2026-12-16 · `b460fde`

- **Fixed:** Auto-close is meant to be ticked in Records. Switching to Records ticked it, but a
  first start with nothing saved (Records is the default mode) left it unticked, since starting
  up isn't a switch. It now starts ticked. Your saved choice still wins after that, and Pathology
  still unticks it.

## Pathology: "REFERRED" and other header words after a name are no longer read as part of it
2026-12-16 · `f08e996`

- **More accurate reading of Pathology names.** On referral and requisition copies, a word
  printed right after the patient's name was taken as part of the first name. Today's
  despeckled second read gave a search ending in "… REFERRED", which SIS can't find. These
  words are now never part of a name: referred, referral, ordering, ordered, requisition,
  provider, attending, facility, insurance, amended, preliminary.
  - Example (made up): "TESTA, MARISOL REFERRED BY CLINIC" now reads as Testa, Marisol (before:
    first name "Marisol Referred").
- Checked against the 137 saved real reports: all read exactly as before.

## Start waits for Show in SIS to finish; a dim layer left with no pop-up is hidden
2026-12-16 · `5e70eb2`

- **Fixed (rare):** Show in SIS opens a chart in the background (about 2 s). Clicking **Start
  Processing**, **Check Files** or **Close Unclosed Cases** in that moment would have had two
  things driving Chrome at once. They now wait until Show in SIS has finished, then go ahead by
  themselves. The log says "Waiting a moment: Show in SIS is still opening a chart…" once.
- **Fixed:** an SIS dim layer left behind with no pop-up in it has no X and ignores Escape, so
  it would keep taking every click. When closing pop-ups finds such a layer, it is now hidden,
  as WalkMe's already was. A layer that still holds a pop-up is never hidden.
- Tests: the waiting (`test_show_in_sis.py`), and on the made-up SIS page a leftover dim layer is
  hidden and the next patient uploads.

## Find in the log with Ctrl+F
2026-12-16 · `726468e`

- **New: Ctrl+F opens a find bar under the log.** A run writes thousands of lines (the 16:39
  run: about 3,600), so finding one patient meant scrolling.
  - Every match is marked in yellow, and the current one in orange. Case is ignored.
  - It starts at the **newest** match. **Enter** (or ▼) goes to the next one, **Shift+Enter**
    (or ▲) to the one before, wrapping around. A count shows "3 of 12", or "no match".
  - The log keeps growing while the bar is open: each step searches again, so new lines count.
  - **Escape** (or ✕) closes the bar and clears the marks.
- Tests: the real window marks every match, starts at the newest, steps both ways and wraps,
  says "no match", and Escape closes it.

## Show in SIS: open a run result's patient in Chrome with one click
2026-12-16 · `4fac97f`

- **New in the run results window: Show in SIS.** Select a row, for example a failed upload or
  a case not closed, and click **Show in SIS**. The program:
  - searches SIS for that row's MRN (Records) or search (Pathology) in its own Chrome, and opens
    the patient's chart;
  - brings Chrome to the front, so you can fix the case by hand.
  - It does nothing else: no case is opened, nothing is uploaded or signed. When the search fits
    more than one patient, nobody is opened and the list stays open in Chrome for you to pick.
  - The button shows only when a row names a patient. It waits while a run or Check Files is
    going, and asks you to open Chrome when it's closed.
- Tests: on the made-up SIS page, the chart opens and nothing else happens. A two-patient
  search opens nobody. In the results window, the button opens the selected row's MRN.

## Close Unclosed Cases: tick the cases with one reason, and copy their MRNs
2026-12-16 · `0f7e019`

- **New in the Close Unclosed Cases checklist:**
  - **Tick only:** shows when the list has cases left open for different reasons. It lists
    each reason with its count, for example "no op note attachment (3)". Choosing one ticks
    just those cases. "All" ticks every case again. With one reason only, it isn't shown.
  - **Copy MRNs** copies the ticked cases' MRNs, each once, comma-separated, as the run results
    already do. The button says "Copied N MRN(s) ✓" for a moment.
  - The "N of M ticked" count sits on the same row.
- Tests: with a real window, a mixed list ticks only the chosen reason, then copies and
  closes those cases. A one-reason list has no chooser.

## Check Files' SIS check waits for a chart's cases only until they're drawn
2026-12-16 · `56a069b`

- **Faster:** after opening each chart, Check Files' SIS check always paused 0.5 s to let SIS
  finish drawing the case panels. It now goes on once the number of panels has held steady for
  0.25 s (never longer than the old 0.5 s), as the Pathology run already did. The 16:39 check
  of 52 patients took 155 s (about 3 s each). This saves up to about 13 s on a check that size.
- The Pathology run and the SIS check now share this one wait.

## A test that only ran over its time limit on a busy computer no longer fails the suite
2026-12-16 · `8bea226`

- Tests only (the program is unchanged):
  - `tests/run_all.py` runs a failing test file once more. If it passes the second time, it
    counts as passed. The line says "on a second try", with what failed the first time. The
    summary lists such files, so a test that keeps needing it can be looked at.
  - `test_case_summary_wait.py` times the program's waits. On a busy computer, a 1.5 s wait
    measured 1.8+ s and failed the suite (seen today). Its upper limits are a bit looser now
    (1.8 → 2.2 s, 1.1 → 1.3 s, 0.75 → 1.0 s). They still catch a wait that grows back to its
    old length.

## Log lines from several threads at once are written one at a time
2026-12-16 · `05ad11a`

- **Fixed (rare):** Check Files reads 3 scans at a time, and the run, the background reading
  and the window all write to the same log file. The writes weren't taken in turn, so two lines
  arriving at the same moment could run into each other in the file. Every write to the log
  file (lines, step timings, error details) now waits its turn.
- README: the pop-up and signed-out behavior from the last two changes.

## Check Files stops looking patients up at once when Chrome closes or SIS signs you out
2026-12-16 · `c85a940`

- **Fixed: a lost SIS made Check Files crawl through every patient left.**
  - **Before:** when Chrome was closed, or SIS signed you out partway through the SIS check,
    each patient left still waited about 30 s for a search box that never came. Then the
    automatic recheck did it all again. For a 52-patient folder, that could be about half
    an hour of nothing.
  - **Now:** when a lookup fails, the program checks whether SIS is still there:
    - **Chrome closed:** the SIS check stops at once. The log says "Chrome was closed during
      the SIS check, so the rest were not looked up". The run checks those patients as it goes.
    - **Signed out:** you're asked to sign in again, as during a run. Click **OK** once
      you're back in, and the check goes on. **Cancel** stops looking patients up (the run
      checks them as it goes).
    - Patients it couldn't look up are not asked about now: nothing could be checked
      anyway. The note beside Check Files counts them as "could not be checked".
- Tests: Chrome closed, signed out then Cancel, and signed out then signed in again, each
  partway through the SIS check.

## SIS pop-ups that cover the page are closed, so one no longer stops every search after it
2026-12-16 · `dd2fc58`

- **Fixed: a newer-style SIS pop-up (PrimeNG) could stop every search.**
  - **Before:** in the 17:31 Pathology Check Files, one chart opened with "no case showed on
    it". After that, an SIS pop-up stayed over the page and took every click. Every
    later search failed with "element click intercepted": the rest of Check Files, the
    second look, and the run started after it. It went on until the pop-up was closed by
    hand. The program could close SIS error messages, WalkMe announcements and the
    attachment window, but not this kind.
  - **Now:**
    - When a click on the search box is taken by a pop-up, the program closes the pop-up
      with its own **X** (or **Escape** when it has none) and clicks again. The log names it:
      "Closed an SIS window that covered the search box: <its title>".
    - A pop-up's own buttons (OK, Yes, …) are never clicked, so nothing gets confirmed.
    - When a chart doesn't show its cases within 15 s and a pop-up is over it, the pop-up is
      closed and the chart gets 8 s more. Before, this was reported straight away as "no case
      showed".
    - Clearing leftover windows between patients now includes these pop-ups. "Screen:" lines
      after a failure say "a dialog is still open" for them too.
- Tests: the made-up SIS page can now show such a pop-up over a chart, with an X or without.
  The next patient is searched and uploaded, and the pop-up's OK button is never clicked.

## A quieter log, Auto-close ticked in Records, and Copy MRNs in the run results
2026-12-16 · `f6d623a`

- **The log no longer gets lines for every scan you add.**
  - **Before:** while you scanned a stack with the program open, each new scan added 2–3
    lines. The 11:14 log had 20 of them: "The folder changed…" or "New scans since Check
    Files…", "Reading N new scan(s) in the background…", "N scan(s) read in the background…".
  - **Now:**
    - Only the first background read is logged (the one while you sign in). Later ones are
      silent: the file count at the top already shows the new scans.
    - Before Check Files, new scans aren't logged at all.
    - After Check Files, the log says **once** that new scans arrived. After that, the status
      beside Check Files keeps a live count, for example "✓ 52/52 MRNs ready · 6 new since".
      A new Check Files starts afresh.
- **Errors no longer dump Selenium's native backtrace into the log.**
  - **Before:** one failed click in today's Pathology run wrote about 70 lines: the message,
    Chrome's session info, and 25 "(No symbol)" lines, twice, plus a Python traceback through
    Selenium's own files.
  - **Now:** the error's first line, then "Where:" with up to 4 lines from this program's own
    files, which is where a fix would go. This applies to failed uploads in both modes, via the
    new `short_error()` and `short_trace()` in `shared.py`.
- **Auto-close is ticked whenever you switch to Records.** Switching to Pathology still unticks
  and hides it. Untick it for a run that shouldn't close cases. At startup the saved choice
  stands.
- **Copy MRNs (N) in the run results window.**
  - It copies the MRN of every patient listed there (failed upload, case not closed, incomplete
    profile), each once, separated by commas, for example "70001, 70002, 70006". The button
    reads "Copied 3 MRN(s) ✓" for a moment.
  - Patients you skipped on purpose and scans with no MRN read are left out. In Pathology, a
    report searched by chart number counts; a name + DOB search doesn't.
- **Tests:**
  - `test_new_folder.py`: one line per Check Files, then the count beside it;
  - `test_preread.py`: a later background read adds nothing to the log;
  - `test_gui.py`: switching to Records ticks Auto-close. The "Escape closes Settings" check
    now gives that window keyboard focus first; it failed now and then while the desktop was
    in use, which is likely what stopped the first v2026.12.16.20 release;
  - `test_unclosed_cases.py`: Copy MRNs, with made-up numbers.

## Closing a case from the chart's summary works; op note and SIS messages read once loaded
2026-12-16 · `4cedf91`

Three faults found while watching today's Records run of 52 patients (all 52 uploaded, 0 failed,
11 min 23 s, about 13 s each).

- **The automatic close retry, and Close Unclosed Cases for a case that failed to close, could
  never close a case.**
  - Both open the patient by MRN, which lands on the chart's case summary. Closing then waited
    up to 8 s for SIS's home button, which only exists inside a case (Attachments, Op Notes),
    not on the summary. This was checked read-only on SIS: no home button on the summary page.
  - In today's run both retries timed out this way. At 13:50 one case in Close Unclosed Cases
    did too. The op-note cases there closed only because their check opens Attachments first.
  - **Now,** when the case summary is already showing and there is no home button, closing goes
    straight on: "Close case: already on the case summary".
  - The fake SIS in the tests now matches the real one (home button only inside a case), with a
    test that closes from the summary: closed in 2.5 s, no time-out.
- **A signed op note whose text hadn't loaded was reported as "0 word(s) of content".**
  - Patient 26 today: SIS showed 1 signed op note in Physician → Op Notes, but the program
    stopped waiting for its text after 3 s and counted 0 words.
  - **Now** it waits up to 6 s for the text. A signed note whose text still hasn't loaded is
    "can't tell": the case stays open with the reason "op note text didn't load in SIS", and
    Close Unclosed Cases checks it again. It is never reported as blank.
  - The garbled log line "but the has only…" now reads "but it has only…".
- **SIS's "can't sign" message was read before SIS had filled it in.**
  - Patient 2 today logged "Sign blocked by SIS:" with nothing after it, so its unclosed reason
    was "blocked by SIS:" instead of "Specimen Results not completed". Patient 3, a moment
    later, read the same message in full.
  - The box is noticed the moment it shows (a speed-up from earlier today), before its text is
    in. **Now** the program waits up to 1.5 s for the text, and logs "(SIS gave no message)" if
    there is none.
- **Tests:**
  - `test_sign.py`: a message that arrives 0.5 s after its box is read in full, and gives the
    right reason;
  - `test_sis_mock_flow.py`: op-note text that loads after 4 s counts, text that never loads is
    "can't tell", and closing works from the summary.

## Check Files remembers what it found, until Clear History
2026-12-16 · `014bebc`

- **Before:** what Check Files found was kept only while the program was open. After a restart,
  Check Files started over:
  - every scan was read again (about 1.8 s each, partly hidden by the background reading);
  - every patient was looked up in SIS again (about 3.5–5 s each);
  - and every MRN or name you had typed for a scan it couldn't read was asked again.
- **Now it is kept in `app/data/check_results.json`,** for each scan: the MRN or search, the
  date of service or collected date, the report date, whether you typed it, and that SIS found
  the patient and case with that search and date.
  - The next Check Files, after a restart too, takes each scan's result from there: no reading,
    no question, no SIS lookup. The log marks it "↷ remembered from <date and time>", with "(you
    typed it)" where you did, and the SIS line says how many were remembered.
  - A remembered result is used only for the same file (same size and modified time) in the same
    mode. A rescanned file is read again; its SIS check still counts if it reads the same MRN
    and date, since that is what SIS confirmed, and is redone if not.
  - A patient you skipped in "Check in SIS", or one SIS couldn't be checked for, isn't
    remembered as found, so it's looked up again next time.
  - The background reading while you sign in skips remembered scans too.
  - Entries for scans that were moved or deleted are dropped when Check Files saves.
- **Only Clear History forgets it.** Its question now says that the Check Files results are
  forgotten as well, and the log says how many. A Check Files already finished in this session
  still counts for the run.
- Saving or reading the file can never stop Check Files: if the file can't be read, the scans
  are read as before and the log says why.
- **Tests:** new `test_check_memory.py` (15 checks):
  - a restart reuses everything, including a typed MRN;
  - a rescan is read again, and SIS is asked again only when the date read changed;
  - the other mode doesn't use the results;
  - a skipped patient is looked up again;
  - Clear History forgets it all;
  - a damaged file doesn't stop Check Files.
- After the full suite, the real `app/data` had no `check_results.json`: the tests write only
  to their own temporary folders.

## Records and Pathology each remember their own folder
2026-12-16 · `5bf39cd`

- **Before:** the program remembered one folder for both modes. Your Records scans are in Scan
  0501 and your Pathology reports in Scan PATH, so a mode often opened the other one's folder.
  - This afternoon, Pathology opened the emptied Records folder. You picked Scan PATH and
    clicked Start a second later, so its 36 s of scan reading happened while you waited
    instead of while you signed in.
  - At the next startup, in Pathology mode, Scan PATH was all uploaded, so the new-day jump
    moved to Scan 0501: the Records folder.
- **Now each mode remembers its own folder,** the one its last Check Files used.
  - Startup opens the saved mode's folder, and switching mode opens that mode's folder, logged
    as "Pathology folder opened: …". The scans are read in the background while you sign in.
  - A folder you pick with Browse stays on mode switches until Check Files has used it, so your
    choice always wins.
  - Settings saved before this count their one folder for the mode saved with it.
- **The new-day jump is stricter.** When a folder is all uploaded, it only moves to a newer folder
  **named like it but for its digits** (Scan 0501 → Scan 0502), never to the other mode's
  folder. Before, any folder with PDFs beside it could be picked: your Scan folder also holds
  Certificates (9 PDFs, never uploaded), which would have been opened had its files been newer.
- Remembering a folder can never stop Check Files: if anything about it fails, it is skipped.
- **Tests:**
  - new `test_mode_folders.py` (16 checks), covering the switching, Browse winning, no change
    while busy or while settings load, and the stricter jump;
  - `test_start_folder.py` now uses numbered folders, as real ones are, plus a check that an
    unrelated newer folder is never opened;
  - also checked in a copy of the real program: startup in Pathology opened the Pathology
    folder, and switching modes moved between the two folders, with both kept in the saved
    settings.

## An op note in SIS counts only if it has real content, not just a signature
2026-12-16 · `1313a12`

- **Your question:** does the program know an op note has words typed in, or only that it's
  signed? It only checked the signature. A note signed with nothing in it, or with only a blank
  template, would have counted.
- **Now a note counts only if it is signed and has at least 20 words of content.** Content is
  the words after a heading's colon plus free-text lines; heading names ("Procedure:",
  "Surgeon:") don't count. Otherwise the case stays open, and the log says so: "…has only N
  word(s) of content (at least 20 needed) — not counted".
- **How the text is read:** worked out on a real open case through the program's own Chrome,
  counting only lengths and line shapes, never the words.
  - SIS loads a note's text only for the note on screen (its `selectedItem`). In the list of
    notes the text stays empty, and its completion figures were 0 or empty on signed notes with
    text, so neither is used.
  - That real note had 16 lines: 11 "Heading: text" lines, 1 empty heading, and 4 free-text
    lines with 121 words. The check counts 148 words of content in it; a blank template has
    about 0.
- **With several op notes,** the program reads the one on screen first, then opens each other
  signed note's tab, until one has content.
- **A closed case** shows its signed departments as a print view, not the Op Notes form. That
  doesn't matter here: only open cases are checked.
- **Tests:** on the made-up SIS page, notes now load their text only when shown, as in SIS.
  New checks:
  - a signed note with 5 words isn't counted;
  - with two notes, the unsigned one on screen is passed over and the signed one's tab is
    opened.

## Close Unclosed Cases keeps each case's reason current
2026-12-16 · `7603a5f`

- **First real use of the op-note check:** Close Unclosed Cases on 16 cases.
  - All 16 had a signed op note in Physician → Op Notes.
  - 13 closed: 7 directly, 6 with Override (all phase times filled, as before).
  - 3 stayed open for other reasons: 2 with Specimen Results not completed, 1 with phase times
    not all filled.
- Those 3 still showed "no op note attachment" in the list, which was no longer why. When Close
  Unclosed Cases can't close a case, the list now shows the latest reason:
  - "Specimen Results not completed" or "Specimen Results unsigned";
  - "phase times not all filled (SIS validation error)";
  - "no signed op note yet";
  - or SIS's own message when it blocks signing.
  The case keeps its place in the list.

## A signed op note in SIS's Physician section counts: those cases close by themselves
2026-12-16 · `4e5bb4f`

- **Before:** a case closed only when a Signed Op Note was **attached**. A run left 16 of 16
  cases open today: none had that attachment. Their op notes were typed or dictated into SIS
  under the case's **Physician → Op Notes** instead, and you had to check each one before using
  Close Unclosed Cases.
- **Now, during a run:** when the only missing file is the Signed Op Note, the program opens
  Physician → Op Notes and reads the case's op notes. If at least one is signed, the case is
  closed as usual and the log says "Other required files present and the op note is signed in
  SIS". If the list is empty or no note in it is signed, the case stays open and goes to Close
  Unclosed Cases as "no signed op note yet".
- **Close Unclosed Cases** checks each case left open for its op note again first: a Signed Op
  Note attachment, or a signed note in Physician → Op Notes. A case with neither isn't closed
  and stays in the list, so a note signed later is picked up the next time. Cases left open by
  an error are closed as before. The checklist's text says so.
- **How "signed" is told:** worked out from three real cases, read through the program's own
  Chrome, with only the page's structure and masked labels read (no patient details):
  - Each note in SIS's op-note list has a `signedBy` field. SIS shows "Signed By:" exactly when
    it is set. The program counts a note as signed only then.
  - The Physician department's check marks and form states don't follow the op note. A signed
    note was seen with the Op Notes form's state empty, and also with it marked done, so they
    aren't used.
  - SIS keeps a hidden second copy of the department list; the program uses the shown one.
- **Never closed on a guess:** with no Physician section, or a list that doesn't load within 8 s,
  the case stays open as before ("no op note attachment").
- The steps that open a case's Attachments page are now shared by the run and Close Unclosed
  Cases. Closing from the Op Notes page waits for that page to go, as it does from Attachments.
- **Tests:** the made-up SIS page now has the department list and an Op Notes form, and the
  end-to-end test covers:
  - a signed note (closed);
  - an unsigned note (left open);
  - an empty list (left open);
  - a note signed later (Close Unclosed Cases closes it);
  - no Physician section (left open);
  - never using the hidden copy of the list.
  Both page scripts were also checked against real SIS, read-only.

## New scans since Check Files are counted in full, in patients
2026-12-16 · `f48644c`

- **Found in the log of a real Records run.** While new scans arrived after Check Files, the
  log said every minute "New scans in the folder since Check Files (2 new file(s))", then 3,
  1, 3, 3, 2, 4. Each number was only what arrived in that minute, though the words said
  "since Check Files". It also said "Reading the 1 scan(s) in the background while you sign
  in" each time, long after you had signed in.
- The notice now counts everything added since Check Files started, and in Records says how
  many patients that is (3 scans each). For example: "New scans since Check Files: 6 file(s),
  2 patient(s)". When the count isn't a multiple of 3, it says a patient may still be scanning.
- "While you sign in" is said only for the first background read. Later ones say "Reading N
  new scan(s) in the background".
- From the same log, nothing else to fix:
  - The second run took 10.5 to 12.8 s per patient.
  - Its SIS check took about 3.7 s per patient.
  - All 6 cases were left open only because the Signed Op Note isn't an attachment, and all 6
    are in the Close Unclosed Cases list (16 in all).

## The attachment list is read in one go: about 3 s less per Records patient
2026-12-16 · `cc1234e`

- **Found in the log of a real Records run** (10 patients, 3 min 44 s, about 22 s each). Reading
  the case's attachment list took 0.8 to 1.2 s each time. The program asked Chrome for each row's
  text separately, one round trip per row (two for the check before closing: shown? and text).
  A chart with about 20 attachments meant 20 to 40 round trips per read, and the list is read
  about 8 times per patient:
  - for the duplicate check, repeated until the list stops changing;
  - before each of the 3 uploads;
  - after each Done, to confirm the upload arrived;
  - for the check before closing.
- Now one browser call returns the text of every row. An element that isn't shown reads as
  empty, as before. If that call ever fails, the program reads row by row as before.
- **Measured on the made-up SIS page,** with a chart of 21 attachments: 10.6 s → 7.4 s per
  patient. Real SIS answers each round trip more slowly, so the saving there should be at least
  as large. The rows and types read are identical both ways, including a hidden row; the
  end-to-end test now checks that.
- Also from that log, unchanged:
  - The 1.3 to 3.9 s after each Done is SIS saving the file and closing its window, which the
    program waits for to prove the upload arrived.
  - Check Files' SIS check took about 5 s per patient.

## Close Unclosed Cases says it lists every open case, from every run
2026-12-16 · `7a251c6`

- The list of unclosed cases was already kept apart from the upload history: Clear History
  never emptied it, and every run added to it instead of replacing it. Nothing on screen said
  so, which made it look like the current run's list.
- Now:
  - the Clear History question says the unclosed cases are not forgotten and Close Unclosed
    Cases still lists all of them;
  - the checklist says it holds every case any run or session left open, and that Clear History
    doesn't remove them;
  - the checklist lists them oldest first.
- New checks: Clear History keeps every listed case, and a run after it adds to the list.
- Cases left open before the list existed (before v2026.12.16.7) were never recorded, so they
  can't be listed. The upload history only has file names and times.

## Changelog: three other settings were tried, not four
2026-12-16 · `446f338`

- **Fixed (changelog only):** the entry below said four other second-read settings were tried.
  There were three: "plain gray" and "Tesseract's column layout" were one setting.

## A scan with no MRN or name is read a second time before you're asked
2026-12-16 · `6812e2d`

- **Improved:** when the first read of a scan finds no MRN (Records) or no patient ID or
  name + DOB (Pathology), the program reads it once more with a despeckle filter before asking
  you. A median filter removes dots and dust (a dirty scanner glass, a faxed or heavily
  compressed page) and keeps the strokes of the letters. A scan the first read handles never
  gets the second read, so normal scans aren't slower.
- **Measured on worn-down copies of real scans** (made in a temporary folder, deleted after;
  the right answer for each is what the program reads from the clean scan):

  | | Before | After |
  |---|---|---|
  | Records facesheets, speckled (10) | 0 read, 10 asked | 10 right |
  | Records facesheets, blurred / low resolution / faded / tilted / mixed (50) | 50 right | 50 right |
  | Pathology reports, speckled (49) | 0 right, 48 asked, 1 off by a letter | 48 right, 1 off by a letter |
  | Pathology reports, blurred and faded (49) | 48 right, 1 off by a letter | the same |

  The second read never gave a wrong MRN or name. The one report off by a letter is the
  first read, before and after: one letter of the name differs on a blurred copy, the DOB is
  right. A search that finds nobody gets the last-name + DOB fallback and the SIS check.
- Three other second-read settings were tried and dropped: 400 dpi, black and white, and
  plain gray read with Tesseract's column layout. On the same copies they found 0 to 1 of the 10
  speckled facesheets.
- The 48 saved past reports replay the same. New test `test_second_look.py`: the second read
  happens only when the first found nothing, and an answer is never invented.

## Check Files looks a patient up twice before asking you
2026-12-16 · `d0e04de`

- **Changed:** when Check Files looked patients up in SIS, any patient it couldn't confirm
  brought up the "Check in SIS" box at once. That happened when the patient wasn't found, more
  than one matched, or the case was missing. The automatic retry only covered uploads that fail
  during the run, so a slow SIS search could still ask you to fix a patient who was fine.
- Now every patient not confirmed is looked up once more, automatically, after the others
  ("AUTOMATIC RECHECK" in the log). A patient found on the second look needs nothing from you.
  Only a patient that fails both times brings up the box, with what the second look found.
- A lookup that ran into an error is looked up again too. If it works then, the patient counts
  as found. If it errors again, the run tries it as usual, as before.
- An unreadable MRN, name or date is still asked about at once. Reading the same scan again gives
  the same result.
- New tests:
  - found on the second look: nothing asked;
  - wrong both times: asked once, after the recheck;
  - an error, then found: counted as found.

## The Windows 11 look keeps the usual text size
2026-12-16 · `3964736`

- **Fixed:** the theme's own text is 14 pixels, while Windows' usual text (the plain look) is 9
  point, 12 pixels. Its checkboxes and radio buttons also had 4 pixels of padding on every side.
  In a narrow window (634 pixels wide) that pushed "Check Files" and "Pre-scan" off the right edge
  and squeezed "Clear History…" to "Clear Histo".
- Now the theme uses 12-pixel text and 2-pixel padding. At 634×840 everything fits again, as in
  the plain look, and the log shows one line more than before. The results table's rows follow
  the smaller text.
- **Measured:** the look doesn't slow the work.

  | | Plain look | Windows 11 look |
  |---|---|---|
  | Complete Records run, 10 patients (made-up SIS page) | 110 s | 109 s |
  | Longest window freeze during the run | 222 ms | 232 ms |
  | 1,000 log lines | the same | the same |
  | Opening the program | | about 0.5 s more |
  | Redrawing after a window resize | about 0.12 s | about 0.36 s |

  The theme draws its buttons from pictures. That costs time when the window opens or is
  resized, not during a run.
- The test checks the text size and the padding.

## The window has a Windows 11 look
2026-12-16 · `74facfd`

- **New:** the program uses the Sun Valley theme (package `sv-ttk`, added to `requirements.txt`):
  rounded buttons and fields, Windows 11 checkboxes and radio buttons, and the Windows 11 font.
  The program's own colors stay as they were: the green Start button, the colored log lines and
  run banners, and the colored rows of the results window.
- A **Windows 11 look** checkbox in Settings (on by default) switches it off. The change shows the
  next time the program opens. If `sv-ttk` isn't installed, the program uses the plain look and
  says in the log to run `Setup/setup.bat`.
- With the theme:
  - The log stays white, with a light frame like the theme's text boxes.
  - The Close Unclosed Cases list sizes itself to its rows, which are taller in the new look, so
    it no longer shows a scrollbar for two cases. It also lost its hard black frame, in both looks.
  - The results window's title uses Segoe UI instead of the log's typewriter font.
- The theme sets its colors before the window is built. Otherwise its color step runs later and
  repaints colors the window set itself (the log went off-white). A test checks the theme's colors
  really apply, the white log, the Settings checkbox, that switching it off is remembered, and the
  plain look when the package is missing.

## Pathology: no fixed pause after the patient page opens
2026-12-16 · `5e98c4b`

- **Faster:** after opening the patient, Pathology always paused 0.5 s "to let the case panels
  finish drawing". Now it goes on once the number of case panels holds steady for 0.25 s,
  never waiting longer than the old 0.5 s. On the made-up SIS page that step dropped from
  0.77 s to 0.57 s, about 0.2 s per report.

## The made-up SIS test covers Pathology too
2026-12-16 · `af52a3c`

- The made-up SIS page now has Specimen Results: a button on every case panel, a report list
  with Reviewed buttons inside its own case, and its own Add Attachment dialog.
- New Pathology checks in `test_sis_mock_flow.py`:
  - a report found by name + DOB goes on the case nearest its collected date (within 7 days),
    and is marked Reviewed;
  - the same report again isn't uploaded twice;
  - a chart showing a different DOB than the report's gets nothing.
- New Records check: an error naming unsigned Specimen Results is never overridden, even with
  every phase time filled.

## A sign error is no longer mistaken for "Specimen Results unsigned"
2026-12-16 · `9e864fd`

- **Fixed (found by the made-up SIS test):** when closing a case brought up an error box with
  Override, the program read the box's text to see whether it was about unsigned Specimen
  Results. Those must never be overridden. It started at the Override button and climbed to
  enclosing parts of the page until the text mentioned "specimen", "mandatory" or "department".
- If the box itself mentioned none of those (for example "Missing items: nursing notes"), the
  climb went past the box into the page. Every case panel on the page has a "Specimen Results"
  button, so the program read "Specimen Results unsigned". It then left the case open instead
  of closing it with Override, even with every phase time filled.
- Now the climb stops before it reaches a part of the page that holds a case panel. A real
  Specimen Results error is still recognized and never overridden; the test checks both.

## Every SIS wait looks 5 times as often: about 1.5 s less per patient
2026-12-16 · `63cb56c`

- **Faster.** Timing each step on the made-up SIS page showed most waits ending about 0.3 s
  after the page was ready. Selenium's waits (for Done, the patient page, the Yes button, and
  so on) look only every 0.5 s by default, so each one ended on average 0.25 s late, and a
  patient goes through about a dozen of them.
- Every wait now looks every 0.1 s. On the made-up page a patient took 7.2 s instead of 8.7 s.
  On the real SIS the saving per wait is the same on average, about 1.5 s per patient,
  whatever SIS's own speed. The waits are no shorter: they still allow as much time as
  before, they just notice sooner. The extra looks are page reads that SIS doesn't see.
- The full test suite, including the made-up SIS test, still passes.

## The SIS steps are tested end to end on a made-up SIS page
2026-12-16 · `6d13667`

- New: `tests/sis_mock.html`, a made-up stand-in for the SIS pages the program uses. It has
  the search box and its result rows, a patient with several cases, case panels with phase
  times, the Attachments page, the Add Attachment dialog (type list, a real file input, Done),
  and closing a case: Yes, the error box with Override and OK, "Case Signed". It is built from
  the selectors in the program and holds made-up patients only.
- New: `test_sis_mock_flow.py` runs the program's real code against it in headless Chrome:
  - a patient with two cases: the three files go to the case on the scan's date, each with its
    type, and the case is closed;
  - the same files again: nothing is uploaded twice, and the closed case's sign toggle isn't
    clicked;
  - a validation error with every phase time filled: closed with Override;
  - a validation error with phase times missing: not overridden, the case stays open, and it's
    put on the Close Unclosed Cases list;
  - no Signed Op Note: uploaded, not closed, listed. Close Unclosed Cases then closes it once
    the op note is there;
  - a name search that fits two patients: neither is opened;
  - no case on the scan's date: nothing is uploaded.
- Checked that the test can fail: with a made-up SIS that silently drops one upload, the
  program reports the patient as failed and doesn't close the case, and the test fails.

## A damaged list of unclosed cases is kept aside, not overwritten
2026-12-16 · `4e93b5a`

- **Fixed:** if `app/data/unclosed_cases.json` couldn't be read (damaged, for example by a
  power cut while saving), it counted as empty, and the next case noted overwrote it. Every
  case it listed was lost without a word.
- Now the damaged file is first kept as `unclosed_cases.json.unreadable-<date>`, the log says
  so, and a new list starts. This matches how the upload history is already protected.
- New checks in `test_unclosed_cases.py`.

## Scans added to the open folder are noticed
2026-12-16 · `4154e5d`

- **Improved:** the folder was read once, when it was opened. Scans the scanner added
  afterwards (or was still writing), for example in a new day's folder that opened by itself,
  weren't counted in "Files found" or read in the background.
- Once a minute, when nothing runs, the program now compares the folder with what it read.
  When scans were added or grew, it updates the count, reads them in the background, and logs
  it. If Check Files had already run, the log says the new scans weren't checked: click Check
  Files again to check them, or the run reads them as it goes, as before. Check Files isn't
  forced to run again, because that would look every patient up in SIS again.
- New checks in `test_new_folder.py`.

## Only one copy of the program runs at a time
2026-12-16 · `dd7faff`

- **Fixed:** the program could be opened twice, for example by double-clicking the shortcut
  twice. Both copies used the same upload history, settings and logs. Each saved its own view
  of the history, so a run in one could miss what the other had just uploaded, or overwrite
  it.
- Now a second start finds the first through a named Windows mutex, brings its window to the
  front (restoring it when it's minimized), and closes itself. If the first is still starting
  and has no window yet, a box says it's already open. Windows releases the mutex when the
  program ends, even after a crash, so the next start is never blocked.
- New test `test_single_copy.py`. It runs two real processes, with a test name and a test
  window, so it doesn't open Chrome.

## Restarting the program can no longer delete yesterday's run log
2026-12-16 · `bfcf701`

- **Fixed:** only the 3 newest logs that recorded a run or Check Files were kept. Starting the
  program 3 times in one day and running Check Files each time deleted yesterday's run log,
  with its errors and step timings. Today this happened when Check Files was run several times
  to test the program, and the earlier run logs were lost.
- Now every work log from the 3 most recent days with work is kept, at most 30 logs. Logs that
  recorded nothing are still deleted. Logs name patients, so they still aren't kept for long.
- New checks in `test_log_retention.py`.

## Left open overnight, the program opens the next day's scan folder
2026-12-16 · `2c09eae`

- **New:** at startup the program already opens the newest folder of scans when the last one
  is all uploaded. Left open, it didn't notice a new folder until a restart or Browse. Now it
  looks once a minute, and right after a run ends. When the open folder is all uploaded (or
  gone), nothing is running, no question box is open, and a new folder with scans to upload
  has appeared beside it, it opens that folder. The log says "New scans: …".
- Only a folder that appeared after the current one was chosen can take over. If you browse
  back to an older, finished folder on purpose, it stays open even if a newer folder with
  scans to upload was already there.
- New test `test_new_folder.py`: run going, question open, folder not finished, a folder you
  browsed back to, the switch itself.
- Checked: replaying the 48 saved real readings with today's code gives the same 48 results.

## A SIS address without https:// still opens
2026-12-16 · `1f8e952`

- **Fixed:** a SIS Complete URL entered in Settings without `https://` (for example
  `sis.example.test/home`) opened an empty Chrome window, then showed "Failed to open browser",
  because Chrome refuses an address without one. The program now adds `https://` when it's
  missing. Addresses that already have one, and `about:` pages, are left alone.
- **Fixed wording:** the "no SIS URL" message pointed to "⚙ Show settings". The button is
  called "⚙ Settings".
- New checks in `test_typed_mrn.py`.

## The Pathology search box writes the date the way SIS wants it
2026-12-16 · `c307c54`

- In the Pathology input box (Check Files, Check in SIS, the retry box), a date typed as
  `1/2/1990`, `1-2-1990` or `1.2.1990` becomes `01/02/1990`, which SIS's search expects.
  Before, it brought up "doesn't match the expected format", and if you clicked Yes the search
  went to SIS as typed. Extra spaces are removed too.
- A 2-digit year (`1/2/90`) is left as typed and still asks, because the century of a birth
  year can't be guessed safely. Impossible dates (month 13) are left alone too.
- New checks in `test_typed_mrn.py`.

## The folder can't be changed mid-run; the MRN box takes pasted MRNs
2026-12-16 · `fd49829`

- **Fixed: Browse during a run or Check Files.** The folder Browse button stayed usable while
  busy. Picking another folder mid-run emptied the MRNs Check Files had read, including the ones
  you typed in. The rest of the run then read every scan again and could ask for those MRNs a
  second time. Browse is now greyed out while busy, like the Records / Pathology buttons, and
  comes back when the run ends.
- **Fixed: a typed folder path was ignored.** You could type in the Batch Folder box, but only
  Browse changed the folder, so the run used the old one without saying so. The box is now
  read-only. Its text can still be selected and copied.
- **Easier MRN entry.** The MRN box now takes `12 345`, `12-345`, `MRN: 12345` or `#12345` as
  12345, instead of asking whether to use a value that isn't 5 digits. Anything less clear,
  such as 4 or 6 digits or an MRN with a date, still asks.
- Code comments brought up to date (Clear History moved and can be undone).
- New test `test_typed_mrn.py`. New checks in `test_keep_awake.py` (Browse locked while busy)
  and `test_gui.py` (the read-only folder box).

## The SIS check knows at once when Chrome isn't on SIS
2026-12-16 · `644f437`

- **Faster:** before looking patients up, the SIS check waited up to 3 seconds for SIS's search
  box. When Chrome showed a blank page or a Chrome error page, it waited all 3 seconds for a
  box that couldn't appear. It now looks at the page address first and answers at once. Check
  Files on the real folder in that state: 3.3 s → about 1 s. On SIS itself nothing changes.
- New checks in `test_sis_check.py`: blank page, Chrome error page, Chrome gone, SIS page.
- Behaviour check on the real program and the real scan folder, SIS check on and off: 10/10
  MRNs ready, no errors or message boxes, the right note in the log each time, and the program
  ended cleanly.

## The checklist shows when each case was left open
2026-12-16 · `b21bcbf`

- Each line of the Close Unclosed Cases checklist now ends with "left open <date time>". An old
  entry stands out, because that case may since have been closed by hand in SIS. A case that
  already reads "Case Signed" is not clicked again.
- New checks in `test_gui.py`. Starting in Pathology mode hides both Auto-close and Close
  Unclosed Cases. Switching to Records shows them again, with the button after the checkbox.

## Cases that failed to close are closed once more at the end of a run
2026-12-16 · `3e065b3`

- **New: automatic close retry.** Failed uploads have been tried once more at the end of a run
  for a while. Cases whose closing failed with an error were not: they waited for you. Those
  errors are usually SIS being slow for a moment, so the end of a Records run now also tries
  each such case once more. It runs after the retry box, so cases from the retries are covered
  too. It opens the patient by MRN, checks the chart, and closes with the same rules.
- A case that closes this way leaves "Case not closed" in the results and the Close Unclosed
  Cases list. One that still fails stays in both. Cases left open for a missing file are not
  retried, because closing again can't help them. Stop skips the close retry.
- **Fixed:** clicking Close Unclosed Cases while a run or Check Files was going did nothing.
  Now a box says to wait until it has finished.
- New checks in `test_unclosed_cases.py`.

## Clear History keeps a copy, and says when it couldn't clear
2026-12-16 · `0012efc`

- **Undo a mistaken Clear History.** The history file is now renamed to
  `processed_files.json.cleared-<date>` instead of being deleted. Only the 3 newest copies are
  kept, all in `app/data`, which is never uploaded to GitHub. To undo, close the program and
  rename the copy back. The question box now says a copy is kept, instead of "This can't be
  undone".
- **Fixed: a clear that failed looked like it worked.** When the file couldn't be deleted (open
  in another program), the error was ignored: the window said it was cleared, but the old
  history came back at the next start. Now, if the file can't be renamed, it is emptied
  instead. If it can't be emptied either, an error box says nothing was changed, and the
  history stays as it was.
- New checks in `test_history.py` (the copy, at most 3 copies, a locked file, a file that can't
  be changed at all). `test_gui.py` was updated.

## A case that already reads "Case Signed" is never clicked again
2026-12-16 · `22a2cee`

- **Fixed (safety):** the sign icon is a sign/un-sign toggle. Closing a case clicked it without
  checking whether the case was already closed. With Close Unclosed Cases that became likely:
  a case in the list may have been closed by hand in SIS meanwhile. Clicking it then could open
  the un-sign prompt, and the next step clicks Yes, reopening a closed case.
- Now, before clicking, the program reads the case's own block. If it says "Case Signed", the
  case counts as closed (it leaves the list) and the icon isn't touched. This applies to runs
  too.
- New check in `test_sign.py`. The normal sign still clicks through and confirms "Case Signed"
  afterwards.

## The results window offers Close Unclosed Cases
2026-12-16 · `6d7a34b`

- When a Records run leaves cases open, its results window lists them ("Case not closed",
  "Incomplete profile"). It now also has a **Close Unclosed Cases (N)…** button, which closes the
  results and opens the same checklist. It is shown only when the list has cases, and never
  after a Pathology run.
- New checks in `test_unclosed_cases.py`, with a real window.

## Close Unclosed Cases, an SIS check setting, Result lines, Clear History beside Open Browser
2026-12-16 · `9c843af`

- **New: Close Unclosed Cases (N)**, beside Auto-close (Records). Some cases stay open after a
  run: closing failed with an error, or the program found no Signed Op Note attachment although
  the op note is in SIS's physician section.
  - Each run now keeps those cases in `app/data/unclosed_cases.json` (git-ignored). That means
    a close that failed with an error, or a profile whose only missing file is the Signed Op
    Note.
  - Left out: cases with other files missing (closing wouldn't fix that), and cases with
    unsigned Specimen Results (SIS would refuse again).
  - The button opens a checklist with every case ticked. Untick a case that should stay open
    (the program can't see the physician section), then **Close ticked cases**.
  - Each case is opened by MRN, its chart checked against that MRN, and closed with the same
    rules as a run: Override only when all phase times are filled.
  - Closed cases leave the list, and so does a case a later run closes. Stop works as in a run,
    and a summary says how many closed.
- **New: SIS check setting.** A Settings checkbox, on by default and remembered, turns off the
  SIS lookup in Check Files. The log then says it was skipped, and the run finds each patient as
  it goes.
- **New: `Result:` lines.** After each patient search, the log shows one `Result:` line per row
  SIS returned (up to 8, then how many more), instead of one line with all rows cut short. The
  last-name search shows them too.
- **Moved: Clear History…** is now in the main window beside Open Browser (it was in Settings).
  It still asks first, and waits until a run or Check Files has finished.
- Checked in the real window: screenshots of the new button, the checklist and the Settings
  window. The checklist was tested with a real window (an unticked case is left out). New test
  `test_unclosed_cases.py`. `test_gui.py` was updated for the moved button.
- Settings saved by an older test setup without the new box now still save (the SIS check counts
  as on).

## Clear History waits until a run or Check Files has finished
2026-12-16 · `fce556b`

- Clear History (in Settings) could be used during a run, while the run was saving each upload
  to that history. Now it says to wait until the run or Check Files has finished.

## Test Mode is read once per run
2026-12-16 · `f49870e`

- Test Mode (in Settings) can be switched at any time. A run read it at the start, to take only
  one patient, and again at the end for the results message. Switched during the run, the
  results could say "only one patient was processed" after a full run, or the reverse. Now
  each run reads it once, at the start, and uses that value throughout (Records and
  Pathology).

## Records / Pathology can't be switched during a run or Check Files
2026-12-16 · `c2ed49c`

- **Fixed:** the mode buttons stayed clickable while a run or Check Files was going. The folder
  was already fixed when a run started, but the mode wasn't. Switching it partway brought up the
  other mode's input box (a name / DOB box for a Records scan, or the other way round). It also
  recorded the wrong mode in the upload history and replay records.
- Now both buttons are locked while a run or Check Files is going, and unlocked when it ends.
- Checked with a real button: a locked click doesn't change the mode. New checks in
  `test_keep_awake.py`.

## Opening the Past cases section waits only until it is open
2026-12-16 · `855b008`

- On a patient page whose Past cases section is closed, the program opens it before looking
  for the case, then always waited 0.5 s. This can happen for every patient, in both modes.
  Now it goes on once the section reads open (its icon turns from + to −), at most the old
  0.5 s. Already open, or no Past section: no wait.
- The two copies of that code are now one helper.
- Headless Chrome: 0.34 s for a section that opens in 0.1 s. The old 0.5 s when it never
  reads open, and no wait when it is already open.
- Other pauses of half a second or more were looked at and kept on purpose: the pause after
  Reviewed (it lets SIS save; a button vanishing doesn't prove that), the 0.5 s after a
  Pathology patient page loads (at most about 0.15 s to gain), and waits that only happen
  after a timeout or on error paths.

## The last fixed pauses in Records wait for proof instead
2026-12-16 · `1e5a06c`

The same rule as the case summary wait: go on as soon as the page proves the step is done,
never later than the old fixed pause.

- **Expanding a collapsed case before closing it** (was 1 s): the panel reads open.
- **After Override** (was 1.5 s): the Override box is gone and the case reads "Case Signed".
- **After Un-Sign Department → Yes** (was 1 s): the Yes box and the Un-Sign button are gone.
  The log says how long it took.
- The pause between patients you set in Settings is unchanged: it's deliberate.
- New test `test_wait_until.py`: done 0.5 s after proof at 0.3 s (instead of 1.5 s), and
  exactly the old pause when there is no proof.

## Closing a case waits for the case summary, not a fixed 1.5 s
2026-12-16 · `b7d6af1`

- After the home button, closing a case always waited 1.5 s. Now it goes on as soon as the
  page proves the case summary is ready: the Attachments page's Add Attachment button is gone,
  and the case list shows dates that hold steady for 0.4 s. Without that proof it waits the
  same 1.5 s as before, never longer.
- On made-up pages in headless Chrome that switch views the way SIS does: 0.73 s when the page
  was ready at 0.3 s. When a second case appeared later, the wait held until the list was steady.
- The log now says how long it took ("case summary ready (0.7s)"). The next Records run with
  auto-close shows the real times in SIS.
- New test `test_case_summary_wait.py`.

## Pathology checks the opened chart's DOB and which case Specimen Results is open on
2026-12-16 · `0f15a5b`

Two checks that act only when the page itself shows the problem. Otherwise the program works
as before.

- **DOB check on the opened chart** (like the MRN check Records has). After a name + DOB search
  opens a chart, the page's DOB labels are read. If there are some and none is the report's
  DOB, the program stops before uploading, and the file goes to the failure list with the
  reason. A chart with no DOB label, or an ID search, isn't checked.
  - A patient with the same name but another DOB is now stopped. If SIS's DOB is right and the
    report's is wrong, search that patient by chart ID.
- **Specimen Results open on another case.** Specimen Results is a toggle, so when it was
  already open the program left it alone, whichever case it was open on. Now, when the page
  shows it inside another case's block of the same patient, the program opens this case's
  instead. Inside this case's block, or when that can't be told, it is left alone, as before.
- Both checked on made-up pages in headless Chrome. New test `test_chart_checks.py`.

## Pathology never opens a lone search row that is another patient
2026-12-16 · `18a1c12`

- **Fixed:** when SIS showed exactly one patient for a search, the program clicked it without
  looking. In Records, the chart's MRN is checked after opening it. In Pathology there was no
  such check: if the list still showed the previous patient's row while SIS redrew it, or
  SIS returned one unrelated patient, the report could go to that chart and be marked
  Reviewed.
- Now, for a name + DOB search, the lone row must show the DOB or the last name, as SIS rows
  do. If it doesn't, the program looks once more after a second (the list may still be
  redrawing). If it still doesn't match, it doesn't open the chart, and the file goes to the
  usual retry and failure list.
- A name spelled differently in SIS still works when the DOB matches. ID searches work as
  before: what SIS shows of an ID in a row isn't known, so it isn't assumed.
- New checks in `test_search_rows.py`.

## README: leaving it to run
2026-12-16 · `4fcb10a`

- New README section "Leaving it to run": the PC stays awake during a run, and questions
  bring the window back. This entry also records the commit before it, which went out
  without its own entry.

## The PC stays awake during a run
2026-12-16 · `25fcc1f`

- **New:** while a run or Check Files is going, Windows doesn't go to sleep. A long run left
  alone used to stop when the PC went to sleep, and SIS could sign out meanwhile. The screen
  may still turn off or lock, and Chrome carries on. When the run ends, or is stopped, Windows
  sleeps as usual again.
- Checked on this PC: Windows accepted the request and held it until it was released.
- New test `test_keep_awake.py`.

## Every question brings the window back
2026-12-16 · `9326feb`

- During a run the window is often minimized or behind Chrome. Some questions brought it
  back (manual MRN entry, results), but the newer ones didn't: signed out of SIS, a scan
  missing or extra, the wrong mode, history not saved, Chrome closed. They could wait unseen
  while the run stood still.
- Now every message box restores the window and flashes its taskbar button first, when the
  window isn't already in front. There's no extra beep: the box makes its own sound. New boxes
  are covered automatically.
- New test `test_box_attention.py`, with a real window.

## Closing a case only ever acts on that case
2026-12-16 · `1b95968`

Two safety fixes in auto-close (Records):

- **Override is decided by this case's own phase times.** Override (signing despite a SIS
  validation error) is allowed only when all 3 phases have Start and End times. That was read
  from the whole page, before the case was expanded. When the case was an older, collapsed one
  and the newest case on the page had all its times, Override could be used on a case whose
  own times were missing. Now the times are read on this case after it is expanded. The whole
  page is used only when the case shows no time cells, as before.
- **No more "first sign icon on the page".** If the dated case couldn't be found again at
  closing time, the program clicked the first sign icon on the page, which could belong to
  another case of the same patient. Now it leaves the case open and says so, and the files
  stay uploaded. The case is then listed with the cases that couldn't be closed.
- New checks in `test_sign.py`.

## Files never go to a canceled case when a live one has the same date
2026-12-16 · `ea5386d`

- **Fixed:** the case is found by the scan's date. When a patient had two cases on that date
  (one canceled and rebooked, for example), the program took whichever came first on the page,
  which could be the canceled one. The other ways of choosing a case (no date, most active)
  already skipped canceled cases; this one didn't.
  - Now a live case is used, and with several, the one with the most recorded. A canceled case
    is used only when it is the only one on that date, with a warning in the log, as before.
  - The same rule applies wherever the case is found by date: uploading, closing the case,
    checking it closed, Pathology, and the SIS check during Check Files. Pathology's
    nearest-date fallback (within 7 days) skips canceled cases too.
- Dates are compared as dates, so 3/4/2026 and 03/04/2026 are the same day.
- **Faster:** the case list is read in one browser call instead of four per case. On a
  made-up page with 12 cases in headless Chrome: 166 ms instead of 577 ms, with identical
  results. The finder runs up to three times per patient. If the one-call read fails, the old
  way is used.
- A case panel that can't be read is skipped, instead of stopping the search.
- New test `test_case_by_date.py`.

## An upload counts only when this file is in the list, and Reviewed matches the whole name
2026-12-16 · `351a990`

- **Fixed: on a return visit, an upload that didn't land could count as done.** After Done, the
  program checked only that the attachment list showed the type (for example Facesheet +
  receipt). On a case that already had an earlier Facesheet, that was true even when the new
  one never arrived. The patient was then marked as uploaded, and auto-close's completeness
  check passed too, because of the old file.
  - Now the upload counts once a row names this file, or the list has one more row of that
    type than before. If the earlier rows are read back and nothing new came, the upload fails,
    so the automatic retry tries again instead of marking the patient done.
  - When the list can't be read, the old type check still decides, so nothing new can fail
    that worked before.
- **Fixed: Reviewed could match the wrong report.** The report's file name was matched as plain
  text, so a report ending in `_1` also matched the row of `_10`. With two matches, the program
  clicked the last Reviewed button, which could belong to the other report. Now only the whole
  file name matches, as the duplicate guard already did.
- New test `test_upload_confirm.py`.

## The mode question never comes during Check Files or a run
2026-12-16 · `47d72b8`

- QA fix for the mode question added two commits ago. If you clicked Check Files or Start just
  as the background reading decided the scans looked like the other kind, the question could
  still show, and Yes would have switched the mode in the middle of Check Files or the run. It
  is now dropped when either is busy (and can be asked again later).
- A scan that is moved or renamed while it is read in the background is skipped cleanly.
- New checks in `test_preread.py`.

## Check Files stops when a scan is missing or extra in Records
2026-12-16 · `109c8a2`

- **New safety check.** In Records, the scans go in groups of 3 per patient, facesheet first. If
  one scan is missing or extra, every group after it shifts, and the patient before that point
  and every patient after it would get the wrong files, on the wrong chart. When the total
  isn't a multiple of 3 this was already caught. But a missing scan and an extra scan elsewhere
  (or two missing) keep the total right and went unnoticed.
- Now Check Files looks at each patient's first scan. If most look like facesheets and some
  don't, it names the first odd one and asks to stop (Yes is the default) before any question
  or upload. You can still choose to go on.
- Measured on the real Records folder: all 10 first scans looked like facesheets, and none of
  the 20 other scans did. So a shift shows up plainly, and the current folder asks nothing.
- It stays quiet when too few patients (under 3) or too few facesheets can be read to judge.
- New test `test_shifted_groups.py`.

## The program notices when the mode doesn't match the scans
2026-12-16 · `db3f0d6`

- **New:** if the folder holds Pathology reports but the mode is Records (or the other way
  round), Check Files used to fail on every scan, and then ask you about each one. Now the
  background reading looks at the first scans it reads. When they plainly are the other kind,
  the program asks once: "The scans in this folder look like Pathology reports, but the mode is
  Records. Switch to Pathology?" Yes switches, and the reading starts again in the right mode.
- How it tells them apart, measured on this computer's scans: "specimen" and "pathology" were in
  all 48 saved Pathology reports and in no facesheet. Two of insurance / guarantor / emergency
  contact were in every facesheet and in no Pathology report. It never switches by itself, asks
  at most once per folder and mode, and asks nothing when the signs are mixed.
- On the real Records folder: Records mode asked nothing (decided after 8 s), and Pathology mode
  suggested Records after 17 s.
- New checks in `test_preread.py`.

## If the upload history can't be saved, you are told
2026-12-16 · `0030d5f`

- The upload history (which files are already uploaded) is saved after every upload. If saving
  failed (a full disk, for example), only a log line said so. The session still remembered the
  uploads, but a new session wouldn't know about them.
- Now a warning box says so once, not once per patient. The next save writes the whole history,
  so every upload of the session is saved as soon as the problem is gone, and the log says so.
  (A scan already on the case is never uploaded twice anyway: the duplicate guard checks the
  file name and type in SIS.)
- New checks in `test_history.py`.

## Errors in the window are shown, not lost, and a missing folder is said plainly
2026-12-16 · `0927180`

- **Fixed: a click that silently did nothing.** When something went wrong inside a button, a
  timer or a setting of the window, Tk printed the error to a console. The shortcut starts the
  program without one, so the click just did nothing and nothing was logged. Now the error is
  written to the log (with full details in the log file) and shown in a box. A repeating error
  shows at most one box every 5 seconds. The program keeps running.
- **Fixed: a scan folder that is gone** (moved, renamed, or on a drive that isn't connected) made
  Check Files and Start do nothing (the error above). Now they say "This folder is no longer
  there", with what to do. The files label says "Folder not found" instead of failing.
- Removed old code for a separate Pathology folder box that no longer exists.
- New test `test_callback_errors.py`.

## Scans are read while you sign in, and closing never leaves the program running
2026-12-16 · `2df4755`

- **New: reading starts before you click.** Reading the scans is the slow part of Check Files
  (about 100 s for 30 Pathology scans). Now, as soon as the program opens with a folder, or you
  pick a folder or switch mode, it reads the scans in the background, three at a time, while you
  sign in to SIS. When you click Start (or Check Files), the scans already read are taken as they
  are, and only the rest are read. On the 30 scans in the current folder, all 30 background
  readings were identical to a fresh read, and the OCR debug report and replay records kept them
  all. The log says when it starts and how many it read.
  - A reading is reused only for the same file (size and time unchanged), mode and Tesseract.
    Scans already uploaded are skipped.
  - When Check Files starts, the background reading takes no new scans. A scan it is reading at
    that moment is finished and used, not read twice.
  - No background reading during a run, or when Tesseract can't be found.
- **Fixed: closing the window during Check Files could leave the program running, unseen,
  forever.** A reading thread asked the window for the mode (Records or Pathology). After the
  window closed, that question waited forever, and Python waits for reading threads before it
  ends. Started with the shortcut (no console), the program then stayed in memory with no window.
  Reading threads now get the mode handed to them and never ask the window.
  - The close test now uses a real window and a real Tk variable. It fails on the old code (the
    program never ended) and ends in 1.6 s now. The fake objects in the old test had hidden this.
  - Closing during the background reading also drops its queue, so the program ends in about 2
    seconds instead of after every remaining scan.
- New test `test_preread.py`, including closing during the background reading.

## The new day's folder opens by itself
2026-12-16 · `229d757`

- **New:** each day's scans arrive as a new folder beside the last one, so you had to click
  Browse and find it every day. Now, when the program opens and the last folder is **all
  uploaded**, it opens the newest folder beside it that still has scans not uploaded. The log
  says which folder and why. If the last folder was moved or deleted, it opens the newest folder
  beside it.
- It never goes back to an older folder. A folder that isn't finished is always reopened, as
  before. "All uploaded" means every scan in Pathology, and every facesheet (the first of each
  three) in Records.
- Also measured for speed, not done (both change what is read, for little gain):
  - Reading the three column strips stacked as one picture: 16% faster, but one more of the 48
    known scans got the wrong name.
  - Turning off Tesseract's second look at inverted text: 1.7% faster, but the text read
    changed on 44 of 48 scans.
- New test `test_start_folder.py`.

## Pathology scans are turned into pictures 25% faster
2026-12-16 · `78a7842`

- Where a scan's reading time goes (12 real Pathology scans, one at a time, 2.97 s each):
  - the three patient-box column reads: 39%
  - the full-page read: 36%
  - turning the page into a picture: 17%
  - whitening table lines: 3%
- Poppler used to make a color picture, which the program then turned gray. Now Poppler makes
  it gray straight away: 0.38 s instead of 0.51 s per page. On all 12 scans the result was
  pixel-for-pixel the same, so what is read can't change. The 48 scans with known answers read
  exactly as before (47 names and all 48 dates right). Together with the earlier faster table
  lines, they took 64.7 s instead of 80.6 s.
- **Records still renders in color.** On a color page, Poppler's gray differs from the
  program's by up to 3 grey levels on about 10% of pixels. No Records scans are on this computer
  to prove that changes nothing, so Records is left as it was.
- Also measured, not done: reading the three column strips stacked as one picture saves 0.37 s
  per scan, but Tesseract reads different words that way on all 12 scans. It would need its own
  accuracy test first.
- New checks in `test_poppler.py`. The 48 saved replays still read the same (the replay record
  doesn't change).

## Records: a folder that isn't in threes is asked about before Check Files
2026-12-16 · `c93acb1`

- Records needs 3 scans per patient, in order. A missing or extra scan shifts every patient
  after it, so their files would go to the wrong chart. The run used to ask "not divisible by 3,
  continue?". But since Start runs Check Files first, that question came after you had answered
  everything else and maybe walked away, and the run waited for it.
- Now Check Files asks first, before reading anything. The question explains the danger, and
  **No** is the default button. No stops Check Files and the run. Yes is remembered for that
  folder and file count, so the run doesn't ask again.
- README: the Tesseract Path setting corrects itself (previous entry).
- New test `test_uneven_files.py`.

## A wrong Tesseract path is fixed by itself, and a missing one stops before reading
2026-12-16 · `64a99fa`

- **Fixed:** with a wrong Tesseract path in Settings (or Poppler missing), Check Files tried to
  read every scan, each one failed, and then you were asked to type every patient by hand.
- Now Check Files and Start first check that Tesseract and Poppler are there:
  - **Wrong path, Tesseract installed:** the program looks in the usual install folders and on
    the PATH. If it finds Tesseract, it puts that path in Settings, saves it, logs it, and goes on.
  - **Tesseract not installed:** nothing starts. A message says to install it from Setup or set
    its path. The run that Start would have begun after Check Files doesn't start either.
  - **Poppler missing:** nothing starts, and a message says to put its zip in Setup.
- New test `test_reading_tools.py`.

## The window always opens where you can see it
2026-12-16 · `6adc932`

- **Fixed:** the window opens at the size and place it had last time. If that place was on a
  second monitor that is no longer connected (a laptop taken off its dock, for example), the
  window opened off-screen, where it can't be seen or reached. Now a saved place that isn't on
  any connected monitor is dropped (the size is kept), and Windows places the window.
- **Fixed:** closing the program while maximized saved the full-screen size as the normal size,
  at -8,-8, and the next start wasn't maximized. Now the last normal size and place are kept, and
  a maximized window opens maximized again.
- A saved size too small to use (under 600×450) is enlarged.
- New test `test_window_position.py`.

## When SIS signs you out mid-run, the run waits for you to sign in
2026-12-16 · `feea2ec`

- **New:** if SIS signs you out during a run (a session timeout), every patient left used to fail
  one after another. Now, after a failed upload, the program looks for a sign-in page: a password
  box showing and no SIS patient search box. If it finds one, the run waits and asks you to sign
  in again in Chrome, then click OK. The failed patient gets its automatic retry later, so
  nothing is lost.
- Clicking OK while still on the sign-in page asks again. Cancel stops the run with "Run stopped:
  signed out of SIS." The window title shows "Sign in to SIS" while it waits.
- An ordinary failure (still signed in) asks nothing, as before.
- New checks in `test_browser_open.py`.

## A run stops when Chrome is closed, instead of failing every patient
2026-12-16 · `ac8da95`

- **Fixed:** if the Chrome window was closed (or chromedriver stopped) during a run, every
  patient left failed one after another. Then the automatic retry failed them all again, and
  then a retry box came up for each one.
- Now, after a failed upload, the program checks whether Chrome is still open. If it isn't, the
  run stops there with "Run stopped: Chrome was closed." and says what to do: Open Browser, sign
  in, Start Processing. Nothing that wasn't uploaded is marked done, so the next run picks up
  where this one stopped. The same check runs in the automatic retry. The check is instant (see
  the previous entry).
- New checks in `test_gui.py`.

## Chrome opens reliably, and never twice
2026-12-16 · `cbf6a54`

- **Fixed: a Chrome window left open from an earlier session.** At startup the program warned
  "auto-launch skipped" and promised to open the browser once that window was closed. It did
  neither: it still tried to open Chrome 800 ms later (which fails while the profile is in use),
  and nothing watched for the window to close. Now auto-launch really waits: the program looks
  every 2 seconds and opens the browser by itself as soon as that window is closed.
- **Fixed: a lockfile left by a Chrome crash** counted as "Chrome is open", so the program
  warned and didn't open the browser. A running Chrome holds the lockfile shut, and the check now
  tests exactly that. A left-over file no longer blocks anything.
- **Fixed: Start after the Chrome window was closed by hand.** The program still thought Chrome
  was open, so the run would have failed every patient. Start now notices, says so, and opens
  Chrome again (sign in, then click Start). This check is instant. A naive check would have
  frozen the window for about 16 seconds when chromedriver itself is gone (measured), so it
  looks at chromedriver's process first.
- **Open Browser** no longer starts a second Chrome when one is open or still starting. It says
  "Chrome is already open." If the window was closed, it opens a new one.
- **Chrome starts in the background**, so the window keeps responding while it starts (about
  2.5 s, longer when Selenium first has to fetch a driver).
- New test `test_browser_open.py`. It fakes a running Chrome by holding the lockfile the way
  Chrome does.

## An empty pause box no longer ends the run
2026-12-16 · `d812f78`

- **Fixed:** the "Pause between patients" box in Settings takes typed text. If it was empty or
  held letters when a patient finished, the run stopped with "Critical error". The rest of the
  patients, the automatic retry and the results window were all skipped. A typed number over 30
  was also used as is (for example 999 seconds between patients), although the box goes only up
  to 30.
- Now the run always gets a number from 0 to 30. When the box is empty or not a number, the last
  saved value is used.
- New test `test_pause_setting.py`.

## Choosing another folder during Check Files no longer mixes the two
2026-12-16 · `4bb036c`

- **Fixed:** Browse works while Check Files runs, but the check kept looking at whichever folder
  was chosen at that moment. Changing folders in the middle mixed the two folders in one check.
  When it finished, it counted as done for the new folder, so Start would skip checking it.
- Now Check Files keeps the folder it started on (the run already did this). A finished check
  counts only for that folder, so Start on another folder runs Check Files first.
- New test `test_check_folder.py`. It fails on the old code.

## The test run can no longer hang on a hidden message box
2026-12-16 · `ee393c6`

- If a change ever stops the program from starting (for example a typo), each test that loads it
  used to wait on the program's "could not start" message box. Under a test run nobody sees that
  box, so `run_all.py` sat there for 10 minutes per test, then stopped with a bare timeout error.
- Now `run_all.py` tells the tests not to show the box, so the error is printed and the test
  fails at once. A broken copy failed in 14 s instead of hanging. A test that does run past 10
  minutes is stopped and listed as FAIL, and the other tests still run.

## Test Mode tries the next patient, not the same one again
2026-12-16 · `9a2045c`

- **Fixed:** Test Mode always took the very first patient (Records) or file (Pathology) in the
  folder. After a good test run that one is already uploaded, so a second test run only said
  "already done" and tested nothing. Now Test Mode takes the first one **not uploaded yet**.
  Check Files in Test Mode reads that same one, so the check and the run agree.
- When everything in the folder is already uploaded, it takes the first one as before, and the
  run reports it as already done.
- The checkbox now reads "Test Mode (one patient or file: the first not uploaded yet)".
- New test `test_test_mode.py`.

## Opening the program no longer deletes the last run's log
2026-12-16 · `cb37782`

- **Fixed:** each time the program opens it starts a new log and kept only the 3 newest. So
  opening and closing it three times without a run deleted the log of the last real run, with
  its errors and step timings. That had already happened on this computer: the 3 logs left only
  recorded startups.
- Now a log that recorded no work (no run and no Check Files) is deleted at the next start, and
  the 3 newest logs that recorded a run or Check Files are kept.
- New test `test_log_retention.py`.

## Faster reading of the patient box, same result
2026-12-16 · `a09965f`

- **Each scan is read about 0.27 s faster.** Before the patient box is read one column at a
  time, the table lines around it are whitened, so Tesseract doesn't read them as letters. That
  step visited the page one pixel at a time in Python (0.36 s per page). It now uses Pillow's
  built-in operations (0.09 s per page). That's about 8% of a scan's reading time.
- **The result is exactly the same.** On 12 real scans every whitened page was pixel-for-pixel
  identical to before. The new test `test_erase_rules.py` keeps the old code as a reference and
  checks identical output on 28 made-up pages (table lines of every shade and width, noise, odd
  sizes, all-black and all-white).
- Also tried and **not** done, because accuracy matters more than a few seconds:
  - Skipping the column read when the full page already gives a name: on one of the 48 saved
    reports the full page confidently gives the wrong name, and only the column read gets it
    right. Nothing in the full-page read tells that report apart from the others.
  - Reading only the top part of each page: some labels sit halfway down the page.

## The program uses its own Poppler 26.09
2026-12-16 · `926aca2`

- **Poppler no longer depends on the PATH.** Poppler turns each PDF page into a picture for the
  OCR. The program used to take whichever Poppler it found on the Windows PATH. On this computer
  that was version 24.08 inside another project's folder, so moving or deleting that folder would
  have stopped scans from being read. Now the program unpacks `Setup/Release-*.zip` into
  `app/poppler/` the first time it starts and always uses that copy.
- **Poppler updated from 25.12 to 26.09.** The new zip was checked against the fingerprint
  (SHA-256) that GitHub lists for it. To update later, put a newer zip in `Setup/`: the program
  unpacks it at the next start and removes the old copy.
- **Same reading, same speed.** On 30 real scans (46 pages), every page from Poppler 26.09 was
  pixel-for-pixel identical to the one from 24.08, so the OCR reads exactly the same text.
  Rendering took 23.5 s against 24.0 s.
- Unpacking takes a few seconds, once, in the background, so the window still opens at once. A
  scan read before it finishes waits for it. A copy that was only half unpacked (the program
  closed part-way) is never used.
- If there is no zip in `Setup/`, the program falls back to the Poppler on the PATH and says so in
  the log, or says how to fix it if there is none.
- New test `test_poppler.py`: unpacking, updating to a newer zip, a half-unpacked copy, a zip that
  tries to write outside `app/poppler`, startup, and every page using the program's copy. It also
  unpacks the real 26.09 zip and renders a PDF page with it.
- README, `Setup/setup.bat` and `Setup/THIRD-PARTY.md` (licence and source link for 26.09) updated.

## Closing the window during Check Files ends the program right away
2026-12-16 · `7e7b03e`

- **Fixed:** closing the window while Check Files was reading left the program running out of
  sight, reading every scan still waiting, which could take minutes. Closing now stops the reading:
  only the scan being read is finished, and the program ends within about a second.
- A new check in `test_parallel_check.py` closes the window part-way through six slow made-up
  scans and checks that the program ends promptly. Before the fix it took the full 6+ seconds.
- The window test now waits for a run's first update to show, instead of checking at a fixed
  0.3 s. On a busy computer the first update can take a little longer to appear, and the test
  failed even though nothing was wrong.

## Live counts under the progress bar
2026-12-15 · `9313810`

- **See how the run is going at a glance.** Under the progress bar, the window now shows
  **✓ uploaded**, **✗ failed** and **↷ skipped** for the current run, updated at every patient
  or file and during both retry steps. Counts of zero are pale; the rest are green, red and grey.
- The counts appear when the first run starts and keep the last run's totals after it ends.

## Clearer window: big Start, Settings in their own window, safer Clear History
2026-12-15 · `7f7cb2d`

- **Start Processing stands out.** It is now a big green **▶ Start Processing** button. **Stop**
  is red while it can be used and grey otherwise, so it's clear at a glance whether something is
  running. Open Browser and Copy OCR Debug are smaller, on the right.
- **Settings open in their own window** (⚙ Settings), next to the main window. Opening them no
  longer squeezes the log down to a few lines. Close with Close, the X or Escape. While Test
  Mode is on, the main window shows **"⚠ Test Mode is ON: first patient only"**.
- **Clear History and the Troubleshooting Guide moved into Settings**, away from Start, since
  they are rarely used.
- **Clear History now asks first.** Before, one click wiped the list of uploaded files with no
  warning. It now says how many files it would forget and that it can't be undone.
- **Shorter welcome in the log.** The `=====` lines and the two-line Browse instruction are
  replaced by "Medical Records Upload is ready." and one line on what to do.

## Failed uploads are retried once by themselves before you are asked
2026-12-15 · `97312b5`

- **An automatic retry at the end of every run.** When the run finishes, each failed upload is
  tried once more with the same MRN or search, without asking you. Many failures are SIS being
  slow for a moment, and these now fix themselves. Only what still fails goes to the retry box.
- Nothing is attached twice: as before, a retry only uploads the parts that are still missing
  (Records), and a report already attached is only marked Reviewed (Pathology).
- The log shows an **AUTOMATIC RETRY** section before the **RETRY PHASE**, the summary says how
  many worked after the automatic retry, and the results window counts them as "Worked on the
  automatic retry". The OCR debug report records each automatic retry in the file's history.

## Start runs Check Files first, then the run by itself
2026-12-15 · `454fcaa`

- **One click to start.** If Check Files hasn't been run for this folder and mode, Start
  Processing runs it first and then starts the run by itself. Every question (a scan that can't
  be read, a patient SIS can't find) now comes before the run, so once the run starts you can
  leave it. If Check Files was already run, Start goes straight to the run as before.
- If Check Files is stopped, or leaves nothing to upload, the run does not start.
- Start now says so right away if the browser isn't open, before reading any scans.
- **Fixed:** running Check Files in one mode and then switching mode used the other mode's
  results (a name and birth date could be used as an MRN). Changing the mode now clears them and
  shows "Pre-scan: not run (mode changed)", and Start checks that the results match the current
  mode and Test Mode setting.

## Check Files reads three scans at a time
2026-12-15 · `a73f264`

- **Check Files reads scans more than twice as fast.** It now reads three files at the same time
  (one per processor core, keeping one free for the window and Chrome). On a real folder of 30
  pathology reports, reading went from 3 min 45 s to 1 min 40 s, and every name, MRN and date
  came out exactly the same as before.
- **The log looks the same as before.** Each file's lines are kept together and shown in folder
  order, even when a later file finishes first.
- **Each reading keeps its own results.** The text, dates and IDs found while reading one file
  can never end up attached to another file. A new test (`test_parallel_check.py`) reads six
  made-up reports, with the first one slowest, and checks that every result stays with its own
  file; it fails if this protection is removed.
- **Stop** still stops after the current file, and files not yet started are not read.

## Commits show the username, not a real name
2026-12-15 · `6462603`

- **Every commit now shows the GitHub username `deng-kevin` as its author,** instead of a real
  name, ready for a public repository. The email was already GitHub's private no-reply address.
  New commits in this copy use the username too. Nothing in the program changed; the commit IDs
  in this changelog were updated to match.

## Setup/THIRD-PARTY.md: licences and source links for the bundled installers
2026-12-15 · `18571c9`

- **The release zip now explains its installers.** `Setup/THIRD-PARTY.md` lists the Python,
  Tesseract and Poppler installers, their licences, and where to get each one's source code.
  Poppler is GPL-licensed, so the link to its source code is included for the version in the zip.

## Privacy guard: block this center's details from every commit
2026-12-15 · `d5b1994`

- **A new automatic check keeps this center's details out of GitHub.** It reads
  `app/data/site.json` and looks for the SIS web address and account name, every ordering
  physician's name (written any way: "Last, First", "First Last" or as code), and a new optional
  list of `private_words` (street, city, initials). It reports only the file, line and kind of
  detail, never the detail itself.
- **Every commit is checked.** Once the git hooks are installed (`python tests/privacy_guard.py
  --install-hooks`), a commit whose files or message contain one of these details is stopped.
  The test run checks the whole repository too.
- A doctor's surname on its own is not flagged, since many are common surnames that also appear
  in the name-reading code.

## Log: a coloured bar for each run; no column-by-column OCR lines
2026-12-15 · `06f32d6`

- **Each run is easy to find in the log.** Runs are numbered from when the program starts. A run
  begins with a coloured bar, for example **RUN 2 · Pathology · Scan PATH · 17 file(s) · started
  15:46**, and ends with **END OF RUN 2 · finished 15:49 · took 3m 2s**. Each run has a different
  colour (blue, purple, teal, brown, then again), so when you scroll up you can see where one run
  ends and the one before it begins. Every patient or file heading also says which run it is in,
  for example **PATIENT 3/14 · run 2**. Check Files has its own grey bar.
- **Less clutter while reading scans.** "Reading the patient box one column at a time" and the
  "Column: ..." lines no longer appear in the log. What that reading saw is kept in the OCR debug
  report instead, under "What the OCR saw".

## OCR debug report: show every correction and the answer that worked
2026-12-15 · `f95bd2a`

- **The OCR debug report now tells the whole story of each file.** Before, it only showed what
  the OCR saw during Check Files. Now, for every scanned file, it shows:
  - what the OCR read;
  - every correction and who made it: what you typed in Check Files, in Check in SIS (including
    "OK with the same text" after adding a case) or at a retry, or the spelling SIS found;
  - the answer that finally uploaded, or that the file was skipped or failed.
- **Files that need a look come first,** each naming the part that was wrong, for example
  `first name: OCR "Anna B" -> correct "Anna"` or `MRN: OCR 70010 -> correct 70001`. Reports
  where the date couldn't be read and the program picked the case are listed too. Files read
  right get one line each.
- The report is saved after Check Files and **updated at the end of the run**; the log says how
  many files need a look. **Copy OCR Debug** copies it, ready to paste into the chat.
- The OCR replay set keeps the same history for each saved report.

## Troubleshooting Guide: in construction
2026-12-15 · `177d303`

- **The old troubleshooting guide is gone.** It was badly out of date: most of the problems it
  described are now caught by the program itself (Check Files, the SIS check, retries and the
  results window). The button now opens a small "in construction" sign, plus one line on what to
  do when a name, MRN or date is read wrong. Escape or Close shuts it.

## Remove launch.vbs: the shortcut replaces it
2026-12-15 · `97c450a`

- **`launch.vbs` is gone.** The **Medical Records Uploader** shortcut does the same job and starts
  the right Python, and VBScript is being phased out of Windows anyway. If the shortcut goes
  missing, run `Setup/make_shortcut.bat` again; `app/launch.bat` also still starts the program.

## Changelog: new commit IDs after the history rewrite
2026-12-15 · `41ea334`

- **Older versions on GitHub no longer contain this center's details.** Every past commit was
  rewritten so the SIS web address, the ordering physicians' names, the street address and the
  center's initials are replaced with made-up ones, as already done for the current version. The
  program itself didn't change. Because rewriting gives every commit a new ID, the IDs in this
  changelog were updated, and release v2026.12.15 was published again from the new history.

## Tests: replace the center's initials and a real date with made-up ones
2026-12-15 · `82c0dd2`

- A privacy check compared the tests with real reports. One test used the center's initials on a
  doctor line, and one used a date that also appears on real reports. Both are now made-up values.
  Nothing in the program changed.

## Prepare the first release zip
2026-12-15 · `22d2508`

- **Releases.** The program can now be downloaded as one zip from the repository's Releases page:
  the program files plus the Python, Tesseract and Poppler installers in `Setup/`. The README's
  new "Getting the program" section and the Setup steps say how to use it.
- A test that listed the program's files through git now lists them directly, so all tests also
  run in an unzipped copy.

## Move the SIS address and doctor list out of the code
2026-12-15 · `4022e86`

- **This center's details are no longer in the code on GitHub.** The SIS Complete web address and
  the list of ordering physicians moved to `app/data/site.json`, a file that stays on this computer.
  Your current values were copied there, so nothing changes in use.
- `app/site.example.json` shows the format with made-up values, for setting up another computer.
  If `site.json` is missing, the program still starts; the log says how to add it, and Open Browser
  asks for the URL instead of opening a blank page.
- The street address and city in a test and in code comments were replaced with made-up ones.

## Changelog: one entry per commit, newest first
2026-12-15 · `47121f3`

- **This file is now in commit order.** Before, all changes sat under one date, sorted by topic, so
  you couldn't see what each commit changed. Now every commit has its own entry here, newest at
  the top, with the same title as the commit.

## Split the program into parts in app/uploader/ (still one program)
2026-12-15 · `73f60e8`

- **The code is split into parts.** The program was one 6,500-line file; it is now 12 files in
  `app/uploader/`, one per area (window, OCR reading, Check Files, SIS search, cases, attachments,
  each mode's run, ...). It is still one program: the same file starts it, every launcher and the
  shortcut work unchanged, and it runs in one window. The code itself was moved, not rewritten:
  every function was checked to be identical, and 26 real scans re-read the same as before.
- The README has a map of which file does what (For developers).

## Keep everything the program writes in app/data/
2026-12-15 · `5d99ca3`

- **One data folder.** Everything the program writes while it runs (logs and failure screenshots,
  upload history, settings, session notes, OCR debug and the OCR replay set) is now in `app/data/`.
  All of it may contain patient information, so it's in one place to back up, wipe or check.
- The first time the new version starts, it moves your existing files there and says so in the
  log. Nothing is overwritten.

## Add requirements.txt; setup.bat installs from it
2026-12-15 · `d8b71dd`

- **`requirements.txt`.** The Python packages and the exact versions the program was tested with
  are now listed in one file. `Setup/setup.bat` installs from it, so a new computer gets the same
  versions.

## Cleanup: remove old backups, an empty marker file and a duplicate launcher
2026-12-15 · `26b916f`

- Removed `app/backups/`: 5 old copies of the script from before version history. They still
  contained real patient names that had been scrubbed from git.
- Removed the empty file `Open launch.vbs to start`, and `app/launch in same folder.bat` (an
  identical copy of `app/launch.bat`).

## Normalize line endings with .gitattributes
2026-12-15 · `9c89e9d`

- **Consistent line endings.** A new `.gitattributes` makes Git store every text file with Unix (LF)
  line endings, whatever tool saved it, and check out `.bat` files with the Windows (CRLF) endings
  they need. Before, some edits saved files with Windows endings, which made GitHub show the whole
  file as changed. Nothing in the program changed.

## Move Test Mode, Input Test and the pause setting into Settings
2026-12-15 · `48facd2`

- **Test Mode, Input Test and Pause between patients moved into ⚙ Show settings.** The main window
  now shows only Mode and Auto-close.
- While Test Mode is on, the settings button reads "Test Mode is ON: first patient only", even with
  the panel folded, so it can't be left on unseen.

## README: the app/*.bat launchers work (they were called out of date)
2026-12-15 · `1b5d17e`

- **README corrected:** `app/launch.bat` and `app/launch in same folder.bat` do start the program;
  the README had called them out of date.

## Shorter startup log; Start hint 5 s after the sign-in message
2026-12-15 · `740fb6b`

- **Shorter startup message.** The log now shows only the title and "Click 'Browse' to select your
  batch folder containing the scanned PDF files". The tip lines, "HOW TO USE THIS PROGRAM" and the
  numbered steps are gone.
- Five seconds after "Please log in to SIS Complete, Switch to Nursing Mode", the log adds
  "Click 'Start Processing' to begin uploads", once there has been time to sign in.

## Add a shortcut that starts the exact Python with the packages
2026-12-15 · `be15619`

- **New shortcut: "Medical Records Uploader".** `Setup/make_shortcut.bat` creates it in the
  project folder, and you can pin it to the taskbar or Start. It starts the exact Python that has
  the program's packages, so a Python update or a second Python can't quietly switch it. It also
  doesn't depend on VBScript, which Windows is phasing out. `launch.vbs` still works as a backup.

## Never fail silently at startup
2026-12-15 · `90f9466`

- **A failed start is never silent.** If the program can't start (for example a missing package),
  a message box says why and how to fix it, and the details are saved to `startup_error.txt` in
  the logs folder (now `app/data/logs/`). Before, nothing appeared at all.

## Add README.md: what the program does, setup, how to use it
2026-12-15 · `062dd70`

- **README.** What the program does, how to set it up on a computer, how to use it, every option
  and button, what it decides on its own, and which files hold patient information.

## Add CHANGELOG.md describing the new features
2026-12-15 · `71bb294`

- **This changelog.** Describes the changes in plain words.

## OCR replay set: re-read past reports after a change, without the scans
2026-12-15 · `ddfe29c`

- **OCR replay set.** After each successful upload, the app saves the OCR text for that report,
  with what it read and what actually worked. It is kept on this computer only (now in
  `app/data/ocr_replay`); no images are saved, the newest 500 are kept, and it never goes to
  GitHub.
- `python tests/replay_ocr.py` rereads every saved report with the current code in seconds and
  lists each one as fixed, broke, changed or partial. A report that used to read right and now
  reads wrong fails `python tests/run_all.py`.

## Close SIS WalkMe announcements that block clicks
2026-12-15 · `c7a4a01`

- **SIS pop-up announcements no longer block the run.** A WalkMe announcement puts a dimmed layer
  over the whole page that swallows clicks. The app now closes the pop-up with its X before
  searching (or hides the layer if there is no X), and the log says "Closed an SIS announcement".

## Check Files: look every patient up in SIS before the run
2026-12-15 · `e10fd36`

Check Files now has a second step: **it looks up every patient in SIS before you click
Start.** It searches each one and finds the case the run would use, without uploading anything.
The log shows a section called **CHECKING N PATIENT(S) IN SIS**.

- **Questions come up front.** If something is wrong, a box titled **"Check in SIS"** asks about it
  right away, instead of the run failing halfway through:
  - no patient found for that name or MRN;
  - more than one patient matches;
  - no case on the date printed on the report (Pathology: none within 7 days);
  - the chart's MRN doesn't match.
- **Your answers are checked on the spot.** Whatever you type is looked up again before Check Files
  moves on.
  - **The case is missing:** add it in SIS, then click OK with the same text.
  - **Skip:** that file is left out of this run but not marked done, so it comes back next time.
    It appears as skipped in the results window.
- **SIS's spelling is used when needed.** If a patient was only found by last name + DOB (because
  the scan garbled the first name), the run searches the name exactly as SIS lists it.
- **SIS isn't open?** This step is skipped with a note, and the run checks patients as it goes,
  like before.
- **Stop** now works during Check Files too.
- **Cost:** about 3 seconds per patient.

## Pathology: split a glued middle initial; second look in the name fallback
2026-12-15 · `da34e71`

- A middle initial printed right against the first name (like "AnnaB") is split off before
  searching.
- If the last-name search sees a list that's still loading, it looks a second time before giving
  up, and logs the rows it saw.

## Duplicate guard: don't upload a scan that is already on the case
2026-12-15 · `d1c6f5d`

- **Records:** if the case already has a file with the same name and type, that file is skipped.
- **Pathology:** if the report is already in Specimen Results, it's only marked Reviewed.

## Quick wins: no pause by default, delete old screenshots, clearer retry message
2026-12-15 · `1f13b2f`

- **No pause between patients by default.** It's now 0 seconds, since the app already waits for
  SIS to finish loading. A saved value of 1 (the old default) moves to 0 once; any other value you
  set is kept.
- **Old failure screenshots are deleted.** Screenshots older than 30 days are removed at startup,
  because they show patient charts.
- **Clearer retry messages.** When SIS finds nobody, the retry box says so plainly. It also tells
  you that retrying the same text will fail again, so you know to fix the spelling, MRN or DOB.

## Pathology: work out the case when the collected date is unreadable
2026-12-15 · `5f1c1eb`

1. It first takes a second, sharper look at the report header.
2. If the date is still unreadable, it picks the case itself: it ignores canceled, future and
   never-started cases, and takes the most recent case that took place. The Reported date is only
   used to rule out cases after it. The Received date is never used.
3. It never asks you.
4. In the results window, such a report shows as **"Check case" (amber)**, with the case used and
   how many others were possible, so you can glance at it in SIS.

## Add automated tests (python tests/run_all.py)
2026-12-15 · `2abd89f`

- **Automated tests.** `python tests/run_all.py` runs every test against fake SIS pages, made-up
  patient data only.

## Start version history for the medical records uploader
2026-12-15 · `1f2bbb3`

- **Version history on GitHub.** The program is kept in the private repository
  `deng-kevin/Medical-Record-Upload`, one commit per change. Logs, scans, screenshots, OCR files
  and history files are never committed, and real patient details were removed from the code
  before it was published.
