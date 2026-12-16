"""Browse during Check Files: the check keeps reading the folder it started on,
and it counts only for that folder (Start on the new folder checks it first)."""
import io, os, sys, queue, types, tempfile, threading, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
threading.excepthook = threading.__excepthook__
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

def make(n):
    d = tempfile.mkdtemp(prefix="chk_")
    for i in range(n):
        open(os.path.join(d, f"scan_{i:02d}.pdf"), "wb").close()
    return d
first, second = make(4), make(4)

c = U.__new__(U)
c._log_file, c._log_q, c._timing = io.StringIO(), queue.Queue(), None
c._on_main_thread = lambda: False
c.mode = types.SimpleNamespace(get=lambda: "Pathology")
c.test_mode = types.SimpleNamespace(get=lambda: False)
c.mrn_cache, c.dos_cache, c.date_collected_cache, c.report_date_cache = {}, {}, {}, {}
c._processed_files, c._check_stop, c._ocr_stories = set(), False, {}
c._ocr_workers = lambda: 1
c._sis_ready = lambda: False
c._write_ocr_debug = lambda: None
c._ui = lambda f, *a, **k: None
c._set_checking_state = lambda active: None
c.check_status_label = types.SimpleNamespace(config=lambda **k: None)
c._dialog_polling_active = True
c.batch_folder = c._check_folder = first
read = []
def search(fp):
    read.append(os.path.dirname(fp))
    c.batch_folder = second          # the user picks another folder mid-check
    c._last_ocr_text_raw = "x"
    return "Test, Made Up 01/01/1950"
c._pathology_search_from_pdf = search
c._extract_date_collected = lambda: "02/01/2026"
c._do_check_files()
check("every scan read came from the folder the check started on",
      len(read) == 4 and set(read) == {first})
check("the check finished", c.check_files_complete)
check("Start on the new folder does not trust that check", not c._check_is_current())
c.batch_folder = first
check("back on the checked folder, the check counts again", c._check_is_current())
print("\nALL PASS" if ok else "\nSOME FAILED")
