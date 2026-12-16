"""OCR debug report: what the OCR read, every correction, and what finally worked (made-up data)."""
import os, sys, json, glob, types, tempfile, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

# Which part was wrong
diff = U._ocr_difference
check("Records: wrong MRN named", diff("Records", "70010", "70001") == ["MRN: OCR 70010 -> correct 70001"])
check("Pathology: only the wrong parts are named",
      diff("Pathology", "Ross, Anna B 01/02/1950", "Ross, Anna 01/02/1950") == ['first name: OCR "Anna B" -> correct "Anna"'])
check("Pathology: last name and DOB both wrong",
      diff("Pathology", "Ros, Anna 01/02/1958", "Ross, Anna 01/02/1950")
      == ['last name: OCR "Ros" -> correct "Ross"', 'DOB: OCR "01/02/1958" -> correct "01/02/1950"'])
check("Pathology: chart ID that didn't work, name did",
      "searched by chart ID" in diff("Pathology", "55599", "Ross, Anna 01/02/1950")[0])
check("same answer (any case) -> nothing wrong", diff("Pathology", "ROSS, ANNA 01/02/1950", "Ross, Anna 01/02/1950") == [])
check("nothing read -> 'OCR found nothing'", diff("Records", None, "70001") == ["OCR found nothing"])

def make(mode="Pathology"):
    u = U.__new__(U)
    u.logs = []; u.log = u.logs.append
    u.mode = types.SimpleNamespace(get=lambda: mode)
    u._data_dir = tempfile.mkdtemp(prefix="ocrdebug_")
    u._no_date_picks = {}
    return u

# A Pathology Check Files + run, four files
u = make()
right, wrong, nothing, skipped, undated = (os.path.join(r"C:\scan", f"p_00{i}.pdf") for i in range(1, 6))
u._last_ocr_text_raw = "Sun Clinical Laboratories\nPatient: Ross, Anna B\nBirth Date: 01/02/1950\n\n--- Name / DOB candidates ---\n  Ross, Anna B 01/02/1950  (score 9)"
for fp, read in ((right, "Cole, Ben 03/04/1960"), (wrong, "Ross, Anna B 01/02/1950"), (nothing, None),
                 (skipped, "Hale, Ty 05/06/1970"), (undated, "Dunn, Eve 07/08/1980")):
    u._record_ocr_debug(fp, read, "12/01/2026")
    u._note_ocr_read(fp, read, None if fp == undated else "12/01/2026")
u._note_fix(wrong, "SIS check: SIS found no patient for 'Ross, Anna B 01/02/1950'.")
u._note_fix(wrong, "Check in SIS: you typed 'Ross, Anna 01/02/1950' -> patient and case found", "Ross, Anna 01/02/1950")
u._note_fix(nothing, "Check Files: OCR found nothing. You typed: Lund, Mo 09/10/1990", "Lund, Mo 09/10/1990")
u._note_outcome(skipped, "left out", note="Check in SIS: you chose Skip")
after_check = u._render_ocr_debug()
check("after Check Files: corrected file says 'not uploaded yet'",
      "corrected, not uploaded yet" in after_check and "Corrected:  Ross, Anna 01/02/1950" in after_check)

# The run: uploads, recorded through _save_replay as in the program
u._ocr_tapes = {fp: {"pages": [], "ocr": [{"psm": 6, "lines": []}]} for fp in (right, wrong, nothing, undated)}
u._no_date_picks[undated] = ("11/30/2026", 2, "Dunn, Eve 07/08/1980")
for fp in (right, wrong, nothing, undated):
    u._save_replay(fp, u._ocr_stories[fp]["current"], u._ocr_stories[fp]["read_date"])
u._note_outcome(wrong, "failed")
check("a later 'failed' never overwrites an upload", u._ocr_stories[wrong]["outcome"] == "uploaded")
report = u._render_ocr_debug()
needs = report.split("NEEDS A LOOK")[1].split("READ RIGHT")[0]
check("needs-a-look list: wrong, nothing, skipped, undated; not the right one",
      all(os.path.basename(f) in needs for f in (wrong, nothing, skipped, undated)) and "p_001.pdf" not in needs)
check("right first time: one line in READ RIGHT, no details section",
      "p_001.pdf" in report.split("READ RIGHT")[1].split("-" * 78)[0] and "[ok] p_001.pdf   read right" not in report)
block = report.split("[X] p_002.pdf   ")[1].split("-" * 78 + "\n\n")[0] if "[X] p_002.pdf   " in report else ""
check("wrong file shows OCR read, correct answer and the wrong part",
      "OCR read:   Ross, Anna B 01/02/1950" in block and "Correct:    Ross, Anna 01/02/1950" in block
      and 'first name: OCR "Anna B" -> correct "Anna"' in block)
check("...and what happened, in order, ending with the upload",
      block.index("SIS found no patient") < block.index("you typed") < block.index("Uploaded with: Ross, Anna"))
check("...and what the OCR saw (header + candidates)", "What the OCR saw:" in block and "Name / DOB candidates" in block)
check("OCR found nothing -> says so, with what you typed", "OCR read:   (nothing)" in report and "You typed: Lund, Mo" in report)
check("skipped -> correct answer unknown", "left out by you (correct answer unknown)" in report)
check("no readable date -> case picked by the program, with the case used",
      "[?] p_005.pdf" in report and "Case used:  11/30/2026  (2 other case(s) were possible)" in report)
check("first lines explain it and warn it has patient details",
      report.startswith("OCR DEBUG  /  Pathology") and "patient details" in report.split("NEEDS A LOOK")[0])

# Replay records keep the history too
rec = json.load(open(glob.glob(os.path.join(u._data_dir, "ocr_replay", "*.json"))[0], encoding="utf-8"))
check("replay record keeps the steps", isinstance(rec.get("steps"), list) and rec["steps"])

# Written to data/ocr_debug.txt, and the end-of-run line says how many need a look
path = u._write_ocr_debug()
check("written to data/ocr_debug.txt", path == os.path.join(u._data_dir, "ocr_debug.txt")
      and open(path, encoding="utf-8").read() == u._render_ocr_debug())
u._report_ocr_debug_after_run()
check("end of run: log says how many need a look", any("OCR debug updated (4 file(s) need a look)" in l for l in u.logs))

# Records: wrong MRN fixed at the retry
r = make("Records")
fp = r"C:\scan\a_001.pdf"
r._note_ocr_read(fp, "70010", "12/01/2026")
r._note_fix(fp, "Run: upload with MRN 70010 failed: SIS found no patient")
r._note_fix(fp, "Retry: you typed MRN 70001", "70001")
r._note_outcome(fp, "uploaded", "70001", "12/01/2026")
rep = r._render_ocr_debug()
check("Records: retry fix shown with the wrong MRN named",
      "MRN: OCR 70010 -> correct 70001" in rep and "Retry: you typed MRN 70001" in rep)

# Nothing scanned yet -> no report
check("no files -> no report, nothing written", make()._render_ocr_debug() == "" and make()._write_ocr_debug() is None)
print("\nALL PASS" if ok else "\nSOME FAILED")
