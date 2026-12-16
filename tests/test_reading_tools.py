"""Before Check Files or a run: Tesseract and Poppler must be there. A wrong
Tesseract path is corrected when Tesseract is found elsewhere; when it can't be
found, nothing starts (before: every scan failed and each was asked about)."""
import os, sys, types, tempfile, threading, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
O = sys.modules["uploader.ocr"]
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

class Entry:
    def __init__(self, v): self.v = v
    def get(self): return self.v
    def delete(self, a, b): self.v = ""
    def insert(self, i, v): self.v = v
errors = []
O.messagebox.showerror = lambda *a, **k: errors.append(a)
d = tempfile.mkdtemp()
real = os.path.join(d, "Tesseract-OCR", "tesseract.exe")
os.makedirs(os.path.dirname(real)); open(real, "w").close()
def make(path):
    u = U.__new__(U)
    u.logs = []; u.log = u.logs.append
    u.tesseract_entry = Entry(path)
    u.saved = 0; u._save_settings = lambda: setattr(u, "saved", u.saved + 1)
    return u

U._TESSERACT_PLACES = ()
import shutil
real_which = shutil.which
shutil.which = lambda name: None

u = make(real)
check("Tesseract where Settings says: ready, nothing changed", u._reading_tools_ready() and u.tesseract_entry.v == real and not u.saved)

U._TESSERACT_PLACES = (os.path.join(d, "Tesseract-OCR", "tesseract.exe"),)
u = make(r"C:\nowhere\tesseract.exe")
check("wrong path, Tesseract in a usual place: found, Settings corrected and saved",
      u._reading_tools_ready() and u.tesseract_entry.v == real and u.saved == 1
      and any("found it at" in l for l in u.logs))

U._TESSERACT_PLACES = ()
shutil.which = lambda name: real if name == "tesseract" else None
u = make("")
check("no path, Tesseract on the PATH: found", u._reading_tools_ready() and u.tesseract_entry.v == real)

shutil.which = lambda name: None
errors.clear()
u = make(r"C:\nowhere\tesseract.exe")
check("Tesseract nowhere: not ready, the user is told", not u._reading_tools_ready() and errors
      and "Tesseract not found" in errors[0][0])

ready = threading.Event(); ready.set()
u = make(real); u._poppler_ready = ready; u._poppler_bin = None
errors.clear()
check("Poppler missing (set up, none found): not ready, the user is told",
      not u._reading_tools_ready() and errors and "Poppler" in errors[0][0])
u._poppler_bin = d
check("Poppler found: ready", u._reading_tools_ready())
u._poppler_bin = None; u._poppler_ready = threading.Event()
check("Poppler still being set up: not blocked here (reading waits for it)", u._reading_tools_ready())

# Check Files does not start without Tesseract
u = make(r"C:\nowhere\tesseract.exe"); u.batch_folder = d; u._start_after_check = True
started = []
u._set_checking_state = lambda a: started.append(a)
u.check_files()
check("Check Files: nothing starts without Tesseract, and the run won't follow",
      not started and not u._start_after_check)
shutil.which = real_which
print("\nALL PASS" if ok else "\nSOME FAILED")
