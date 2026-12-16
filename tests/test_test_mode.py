"""Test Mode takes the first patient or file NOT uploaded yet (before: always the
very first, so a second test run only skipped the one already done)."""
import io, os, sys, queue, types, tempfile, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
import threading
sys.excepthook = sys.__excepthook__
threading.excepthook = threading.__excepthook__   # print thread errors, no message box
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

folder = tempfile.mkdtemp(prefix="testmode_")
names = [f"scan_{i:02d}.pdf" for i in range(1, 10)]          # 3 Records patients
for n in names:
    open(os.path.join(folder, n), "wb").close()
done = lambda *ns: {os.path.join(folder, n) for n in ns}

u = U.__new__(U)
u._processed_files = set()
check("nothing uploaded: the first patient", u._first_not_done(folder, names, 3) == names[0:3])
u._processed_files = done("scan_01.pdf")
check("patient 1 uploaded: patient 2", u._first_not_done(folder, names, 3) == names[3:6])
u._processed_files = done("scan_01.pdf", "scan_04.pdf")
check("patients 1 and 2 uploaded: patient 3", u._first_not_done(folder, names, 3) == names[6:9])
u._processed_files = done("scan_01.pdf", "scan_04.pdf", "scan_07.pdf")
check("all uploaded: the first (the run then reports it as already done)", u._first_not_done(folder, names, 3) == names[0:3])
u._processed_files = done("scan_02.pdf")
check("a patient is judged by its first file (the facesheet)", u._first_not_done(folder, names, 3) == names[0:3])
u._processed_files = done("scan_01.pdf", "scan_02.pdf")
check("Pathology (one file each): the first file not uploaded", u._first_not_done(folder, names) == ["scan_03.pdf"])
del u._processed_files
check("no history loaded yet: the first", u._first_not_done(folder, names) == ["scan_01.pdf"])

# Check Files in Test Mode reads the same one the run will upload
c = U.__new__(U)
c._log_file, c._log_q, c._timing = io.StringIO(), queue.Queue(), None
c._on_main_thread = lambda: False
c.batch_folder = c._check_folder = folder
c.mode = types.SimpleNamespace(get=lambda: "Pathology")
c.test_mode = types.SimpleNamespace(get=lambda: True)
c.mrn_cache, c.dos_cache, c.date_collected_cache, c.report_date_cache = {}, {}, {}, {}
c._processed_files, c._check_stop, c._ocr_stories = done("scan_01.pdf", "scan_02.pdf"), False, {}
c._ocr_workers = lambda: 1
c._sis_ready = lambda: False
c._write_ocr_debug = lambda: None
c._ui = lambda f, *a, **k: None
c._set_checking_state = lambda active: None
c.check_status_label = types.SimpleNamespace(config=lambda **k: None)
c._dialog_polling_active = True
read = []
def search(fp):
    read.append(os.path.basename(fp)); c._last_ocr_text_raw = "x"; return "Test, Made Up 01/01/1950"
c._pathology_search_from_pdf = search
c._extract_date_collected = lambda: "02/01/2026"
c._do_check_files()
check("Check Files in Test Mode reads the first file not uploaded yet", read == ["scan_03.pdf"])
print("\nALL PASS" if ok else "\nSOME FAILED")
