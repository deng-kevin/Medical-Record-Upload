"""Facesheets are read top half first (where the MRN and Date of Service are),
the whole page only when something is missing there; the page is rendered once.
Made-up values only. Args: <uploader.py>"""
import os, sys, time, tempfile, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
from PIL import Image
U = m.MedicalRecordsUploader
CF = sys.modules["uploader.check_files"]

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

W, H = 2550, 3300
def page(rows):
    """rows: (fraction of the page height, text) -> Tesseract-like lines."""
    out = []
    for frac, text in rows:
        top, words, left = int(H * frac), [], 60
        for w in text.split():
            words.append({"text": w, "left": left, "top": top, "h": 40}); left += 30 * len(w) + 20
        out.append({"anchor": top, "top": top, "h": 40, "words": words, "text": text})
    return out

FACE = [(0.05, "Facesheet"), (0.12, "Patient Name: TESTER, ANNA  Preferred Name:"),
        (0.15, "Race: Ethnicity: Marital Status: Religion: Pronouns:"),
        (0.20, "MRN: 70123  DOB: 01/02/1980"), (0.28, "Procedure Laterality: Left"),
        (0.36, "Date of Service: 11/20/2099  Start Time: 07:30"),
        (0.60, "Insurance  Guarantor  Emergency Contact"), (0.80, "Primary Insurance: Made-up Health")]
state = {"rows": FACE, "reads": [], "renders": 0}
def fake_read(self, image, psm=6):
    state["reads"].append(image.size)
    return [ln for ln in page(state["rows"]) if ln["top"] + ln["h"] <= image.size[1]]
def fake_convert(path, **kw):
    state["renders"] += 1
    return [Image.new("RGB", (W, H), "white")]
U._tesseract_read = fake_read
m.pdf2image.convert_from_path = fake_convert

class Var:
    def __init__(s, v): s.v = v
    def get(s): return s.v
def new():
    u = U.__new__(U); u.logs = []; u.log = u.logs.append
    u.tesseract_entry = Var(""); u.mode = Var("Records")
    return u

tmp = tempfile.mkdtemp(prefix="tophalf_")
pdf = os.path.join(tmp, "20991120_001.pdf"); open(pdf, "wb").write(b"%PDF-made-up")

# 1. The usual facesheet: found in the top half, one Tesseract pass on half a page.
u = new()
mrn = u.extract_mrn_from_pdf(pdf); dos = u._extract_date_of_service()
check(f"usual facesheet: MRN and date found ({mrn}, {dos})", mrn == "70123" and dos == "11/20/2099")
check("…read on the top half only (no whole-page pass)",
      state["reads"] and set(state["reads"]) == {(W, H // 2)})
check("…and the top half still reads as a facesheet (files-out-of-order check)",
      CF.CheckFilesMixin._looks_like(u._last_ocr_text_raw) == "Records")
check("…and the page image isn't kept after the read", u._page_cache is None)

# 2. MRN lower on the page (another layout): the whole page is read, rendered once.
state.update(rows=[(0.05, "Facesheet"), (0.36, "Date of Service: 11/21/2099"),
                   (0.70, "MRN: 70124")], reads=[], renders=0)
u = new()
mrn = u.extract_mrn_from_pdf(pdf)
check(f"MRN below the top half: found on the whole page ({mrn})", mrn == "70124")
# (each size may be read twice: these made-up pages are sparse enough for the
# reader's sparse-page second pass)
check("…top half first, then the whole page",
      state["reads"][0] == (W, H // 2) and state["reads"][-1] == (W, H))
check("…and the PDF was rendered once, not twice", state["renders"] == 1)

# 3. Date missing from the top half: whole page too (both are needed).
state.update(rows=[(0.20, "MRN: 70125"), (0.75, "Date of Service: 11/22/2099")], reads=[], renders=0)
u = new()
mrn = u.extract_mrn_from_pdf(pdf); dos = u._extract_date_of_service()
check(f"date below the top half: whole page read, both found ({mrn}, {dos})",
      mrn == "70125" and dos == "11/22/2099" and state["reads"][-1] == (W, H))

# 4. A file changed on disk (scanned again) is rendered again, never served from before.
state.update(rows=FACE, reads=[], renders=0)
u = new()
u._ocr_begin(pdf)
u._pdf_pages(pdf, first_page=1, last_page=1, dpi=300)
os.utime(pdf, (time.time() + 60, time.time() + 60))
u._pdf_pages(pdf, first_page=1, last_page=1, dpi=300)
check("a file changed between two reads is rendered again", state["renders"] == 2)

# 5. Page kind from the facesheet labels: other scans don't match.
L = CF.CheckFilesMixin._looks_like
check("top half of a facesheet: Records",
      L("Race: Ethnicity: Marital Status: Religion: Pronouns: MRN") == "Records")
check("insurance card or medical record text: not a facesheet",
      L("Member ID Group Rx BIN Copay  History and Physical  Assessment Plan") is None)
check("only two of the labels: not enough", L("Ethnicity  Religion") is None)
check("Pathology report still Pathology", L("Surgical Pathology Report  Specimen") == "Pathology")

# 6. The facesheet's name, from its "Name: LAST, FIRST … Sex: … MRN:" line.
R = sys.modules["uploader.reading"]
row = lambda t: [{"text": t}]
check("facesheet name: Last, First (middle kept with the first name)",
      R._facesheet_name(row("Name: TESTER, ANNA MAE Sex: Female MRN: 70123")) == ("TESTER", "ANNA MAE"))
check("…a middle initial with a period: kept, without the period",
      R._facesheet_name(row("Name: TESTER, ANNA M. Sex: Female MRN: 70126")) == ("TESTER", "ANNA M"))
check("…a hyphenated last name", R._facesheet_name(row("Name: DE-TEST, LI Sex: Male MRN: 70124")) == ("DE-TEST", "LI"))
check("…no Sex label after it: not read (no guess)", R._facesheet_name(row("Name: TESTER, ANNA MRN: 70125")) is None)
check("…a Preferred Name line isn't it", R._facesheet_name(row("Preferred Name: Annie")) is None)

# 7. The facesheet DOB used for the SIS cross-check: only when the page agrees on it.
L = lambda *ts: [{"text": t} for t in ts]
check("patient DOB: one DOB label -> that date",
      R._patient_dob(L("Name: TESTER, ANNA Sex: Female MRN: 70123", "DOB: 03/04/1955")) == "03/04/1955")
check("…a guarantor's DOB elsewhere on the page: no DOB (nothing checked, never a right MRN refused)",
      R._patient_dob(L("DOB: 03/04/1955", "Guarantor: TESTER, BOB  DOB: 07/08/1950")) is None)
check("…the same date under two labels is fine",
      R._patient_dob(L("DOB: 03/04/1955", "Birth DOB: 03/04/1955")) == "03/04/1955")
print("\nALL PASS" if ok else "\nSOME FAILED")
