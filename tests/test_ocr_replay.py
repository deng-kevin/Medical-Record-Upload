"""OCR replay set: record -> save after success -> replay detects changes. Made-up data only."""
import os, sys, json, glob, tempfile, importlib.util, io, contextlib
here = os.path.dirname(os.path.abspath(__file__))
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
U = m.MedicalRecordsUploader
from PIL import Image

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

REPORT = ["Sun Clinical Laboratories  Surgical Pathology Report",
          "Patient: ROSS, IDA          Client: Valley Endoscopy Center",
          "DOB: 01/02/1960   Sex: F    Patient ID: 55501",
          "Date Collected: 12/01/2026   Received: 12/02/2026   Reported: 12/03/2026",
          "DIAGNOSIS: colon, biopsy, benign mucosa with no specific changes"]

def lines_of(rows):
    out = []
    for r, text in enumerate(rows):
        top = 100 + 40 * r
        words, left = [], 50
        for w in text.split():
            words.append({"text": w, "left": left, "top": top, "h": 20}); left += 12 * len(w) + 10
        out.append({"anchor": top, "top": top, "h": 20, "words": words, "text": " ".join(text.split())})
    return out

class Var:
    def __init__(s, v): s.v = v
    def get(s): return s.v

def new(folder):
    u = U.__new__(U); u.logs = []; u.log = u.logs.append
    u.tesseract_entry = Var(""); u._data_dir = folder; u.mode = Var("Pathology")
    return u

tmp = tempfile.mkdtemp(prefix="replaytest_")
pdf = os.path.join(tmp, "12012026_001.pdf"); open(pdf, "wb").write(b"%PDF-fake")
calls = []
def fake_read(self, image, psm=6):
    calls.append((psm, image.size)); return lines_of(REPORT)
real_read, real_convert = U._tesseract_read, m.pdf2image.convert_from_path
U._tesseract_read = fake_read
m.pdf2image.convert_from_path = lambda path, **kw: [Image.new("RGB", (850, 1100), "white")]

# 1. Record during a read, then save after a "successful upload"
u = new(tmp)
search = u._pathology_search_from_pdf(pdf); date = u._extract_date_collected()
u._note_ocr_read(pdf, search, date)
check("reading a report records its OCR calls", len(u._ocr_tapes[pdf]["ocr"]) == len(calls) and calls)
u._save_replay(pdf, search, date)
saved = glob.glob(os.path.join(tmp, "ocr_replay", "*.json"))
rec = json.load(open(saved[0], encoding="utf-8")) if saved else {}
check("successful upload saves one replay record (read, worked, OCR)",
      len(saved) == 1 and rec["read"] == search and rec["worked"] == search and rec["tape"]["ocr"] and not rec["corrected"])
check("saved record has no images, only text and page sizes", "sizes" in json.dumps(rec["tape"]["pages"]) and len(json.dumps(rec)) < 200_000)

u._save_replay(pdf, "70777", date)
rec = json.load(open(glob.glob(os.path.join(tmp, "ocr_replay", "*.json"))[0], encoding="utf-8"))
check("a corrected entry is marked corrected (same file -> same record, overwritten)",
      rec["corrected"] and rec["worked"] == "70777" and len(glob.glob(os.path.join(tmp, "ocr_replay", "*.json"))) == 1)
u._save_replay(pdf, search, date)   # back to the uncorrected record for the replays below

# 2. Replay: no Tesseract, no PDF
U._tesseract_read = lambda self, image, psm=6: (_ for _ in ()).throw(AssertionError("Tesseract called in replay"))
m.pdf2image.convert_from_path = lambda *a, **k: (_ for _ in ()).throw(AssertionError("PDF opened in replay"))
sys.argv = [sys.argv[0], SCRIPT, os.path.join(tmp, "ocr_replay")]
spec2 = importlib.util.spec_from_file_location("replay_ocr", os.path.join(here, "replay_ocr.py"))
r = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(r)

def set_everywhere(name, value):
    """Replace a module-level name in the program and in every part of the uploader package."""
    for mm in [r.m] + [v for k, v in sorted(sys.modules.items()) if k.startswith("uploader.")]:
        if hasattr(mm, name):
            setattr(mm, name, value)
r.m.MedicalRecordsUploader._tesseract_read = U._tesseract_read
r.m.pdf2image.convert_from_path = m.pdf2image.convert_from_path
buf = io.StringIO()
with contextlib.redirect_stdout(buf): code = r.main()
check("replay with unchanged code -> same, exit 0 (no Tesseract, no PDF)", code == 0 and "1 same" in buf.getvalue())

# 3. A reader change that breaks the result is caught
orig = r.m._chart_id_from_lines
set_everywhere("_chart_id_from_lines", lambda lines: ("55599", []))
buf = io.StringIO()
with contextlib.redirect_stdout(buf): code = r.main()
check("a change that alters a working result -> 'broke', exit 1", code == 1 and "broke" in buf.getvalue())
set_everywhere("_chart_id_from_lines", orig)

# 4. The code asks for OCR that was never recorded (e.g. a new crop) -> 'partial', not judged
rf = glob.glob(os.path.join(tmp, "ocr_replay", "*.json"))[0]
keep = open(rf, encoding="utf-8").read()
rec = json.loads(keep); rec["tape"]["ocr"] = rec["tape"]["ocr"][1:]
open(rf, "w", encoding="utf-8").write(json.dumps(rec))
buf = io.StringIO()
with contextlib.redirect_stdout(buf): code = r.main()
check("OCR the code asks for was never recorded -> 'partial', not 'broke'",
      "1 partial" in buf.getvalue() and code == 0)
open(rf, "w", encoding="utf-8").write(keep)

# 5. Only the newest 500 records are kept
folder = os.path.join(tmp, "ocr_replay")
for i in range(505):
    open(os.path.join(folder, f"old{i:04}.json"), "w").write("{}")
    os.utime(os.path.join(folder, f"old{i:04}.json"), (1_000_000 + i, 1_000_000 + i))
U._tesseract_read = fake_read
m.pdf2image.convert_from_path = lambda path, **kw: [Image.new("RGB", (850, 1100), "white")]
u = new(tmp); u._pathology_search_from_pdf(pdf); u._save_replay(pdf, "x", None)
left = os.listdir(folder)
check("only the newest 500 records are kept", len([f for f in left if f.endswith(".json")]) == 500 and "old0000.json" not in left)

# 6. Nothing is saved when the file was never read in this session
u = new(tmp); u._save_replay(os.path.join(tmp, "other.pdf"), "x", None)
check("no recorded OCR -> nothing saved", len(os.listdir(folder)) == 500)

U._tesseract_read, m.pdf2image.convert_from_path = real_read, real_convert
print("\nALL PASS" if ok else "\nSOME FAILED")
