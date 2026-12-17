"""Fixes from a review of the scan reading (ocr.py, reading.py). Made-up lines and
values only; no Tesseract, no images.
Run: python test_reading_review.py <path to medical_records_uploader.py>"""
import os, sys, threading, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
R = sys.modules["uploader.reading"]
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

def L(text):
    """One OCR line: its words, left to right."""
    x, words = 100, []
    for w in text.split():
        words.append({"text": w, "left": x, "top": 100, "width": 10 * len(w), "height": 20, "conf": 95})
        x += 10 * len(w) + 10
    return {"words": words, "text": text}

# 1. '!' read for a 1 inside an MRN is a 1, not dropped.
mrn, _ = R._mrn_from_lines([L("MRN: 12!456")])
check(f"'MRN: 12!456' reads 121456, not 12456 ({mrn})", mrn == "121456")

# 2. A ZIP on the line under a printed 6-digit MRN doesn't tie with it.
mrn, ranked = R._mrn_from_lines([L("MRN: 123456"), L("Lake View, CA 90000")])
check(f"6-digit MRN with a ZIP on the next line: the MRN ({mrn})", mrn == "123456")
mrn, _ = R._mrn_from_lines([L("MRN:"), L("54321")])
check("an MRN on the line under a bare label is still found", mrn == "54321")

# 3. Another short label before "Date" is not a garbled "Birth Date".
for label in ("Rpt Date", "Svc Date", "Adm Date", "Rec Date"):
    check(f"'{label}: 11/10/2026' is not a DOB label", not R._DOB_LABEL_RE.search(f"{label}: 11/10/2026"))
check("…a garbled Birth ('t Date') still is", bool(R._DOB_LABEL_RE.search("'t Date: 03/09/1961")))

# 4. The referring doctors' surnames are per reading thread.
seen = {}
both_set = threading.Barrier(2)
def worker(name, surnames):
    R._PAGE_REFERRING.surnames = surnames
    both_set.wait()                       # the other thread has written its own by now
    seen[name] = R._page_referring_surnames()
ts = [threading.Thread(target=worker, args=("a", {"healwell"})),
      threading.Thread(target=worker, args=("b", {"smith"}))]
for t in ts: t.start()
for t in ts: t.join()
check(f"two reports read at once keep their own referring doctors ({seen})",
      seen == {"a": {"healwell"}, "b": {"smith"}})

# 5. The flow in extract_mrn_from_pdf, with faked reads.
def flow(reads):
    """reads: {(top, despeckle): (lines, raw text)}"""
    u = U.__new__(U); u.logs = []; u.log = u.logs.append
    u._ocr_begin = lambda p: None
    done = []
    def read(pdf, max_pages, gray=False, despeckle=False, top=None):
        done.append((top, despeckle))
        lines, raw = reads.get((top, despeckle), ([], ""))
        u._last_ocr_text_raw, u._last_ocr_text, u._ocr_column_notes = raw, raw, [raw]
        return lines
    u._read_pdf_lines = read
    return u, u.extract_mrn_from_pdf("C:/x/face.pdf"), done
u, mrn, done = flow({(0.5, False): ([L("MRN: 54321")], "top"),
                     (None, False): ([L("Medical Rec"), L("Date of Service: 11/03/2026")], "full"),
                     (None, True): ([L("nothing here")], "despeckled")})
check(f"the top half's MRN is kept when the whole page loses it ({mrn})", mrn == "54321")
check("…the date comes from the whole page", u._structured_dos == "11/03/2026")
check("…and the text kept is the top half's (the read that was used)", u._last_ocr_text_raw.startswith("top"))
u, mrn, done = flow({(0.5, False): ([L("Name: X")], "top"),
                     (None, False): ([L("Date of Service: 11/03/2026")], "full"),
                     (None, True): ([L("still nothing")], "despeckled")})
check("no MRN anywhere: the despeckled read's text isn't kept when it wasn't used",
      mrn is None and (None, True) in done and u._last_ocr_text_raw.startswith("full"))

# 6. The OCR debug evidence: page 2 is trimmed with page 1, notes kept apart.
u = U.__new__(U); u.logs = []; u.log = u.logs.append
u._structured_chart_id = None; u._ocr_column_notes = []
page = "\n".join(f"line {i}" for i in range(60))
u._last_ocr_text_raw = page + "\n\n--- Page Break ---\n\n" + page
u._note_ocr_candidates("Name candidates", [{"value": "V", "score": 90, "where": "w"}])
u._scan_mode = "Pathology"
u._record_ocr_debug("C:/x/report.pdf", "V")
ev = u._ocr_stories["C:/x/report.pdf"]["evidence"]
check(f"a 2-page report's evidence is trimmed ({len(ev)} lines) and keeps the candidate notes",
      len(ev) <= 45 and any("Name candidates" in e for e in ev))

print("\nALL PASS" if ok else "\nSOME FAILED")
