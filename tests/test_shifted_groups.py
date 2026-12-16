"""Records: each patient's first scan must be a facesheet. When most first scans
are and one isn't, a scan is probably missing or extra (files would go to the
wrong chart): Check Files asks to stop before anything is asked or uploaded."""
import io, os, sys, queue, types, tempfile, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

FACE = "Patient Information  Insurance: Made Up Plan  Guarantor: self  Emergency Contact: none  MRN 1000"
CARD = ""
NOTE = "Progress note  MRN 1000"
def run(texts, answer=True):
    folder = tempfile.mkdtemp(prefix="groups_")
    for i, _ in enumerate(texts):
        open(os.path.join(folder, f"scan_{i:02d}.pdf"), "wb").close()
    by_name = {f"scan_{i:02d}.pdf": t for i, t in enumerate(texts)}
    u = U.__new__(U)
    u._log_file, u._log_q, u._timing = io.StringIO(), queue.Queue(), None
    u._on_main_thread = lambda: False
    u.batch_folder = u._check_folder = folder
    u.mode = types.SimpleNamespace(get=lambda: "Records")
    u.test_mode = types.SimpleNamespace(get=lambda: False)
    u.mrn_cache, u.dos_cache, u.date_collected_cache, u.report_date_cache = {}, {}, {}, {}
    u._processed_files, u._check_stop, u._ocr_stories = set(), False, {}
    u._ocr_workers = lambda: 1
    u._sis_ready = lambda: False
    u._write_ocr_debug = lambda: None
    u._ui = lambda f, *a, **k: None
    u._set_checking_state = lambda active: None
    u.check_status_label = types.SimpleNamespace(config=lambda **k: None)
    u._dialog_polling_active = True
    u._start_after_check = True
    u.check_files_complete = False
    asked = []
    u._ui_wait = lambda f, *a, **k: asked.append((a[0], a[1], k)) or answer
    def read(mode, path):
        raw = by_name[os.path.basename(path)]
        return {"result": "1000" if "MRN" in raw else None, "date": None, "report_date": None,
                "raw": raw, "lines": []}
    u._read_scan = read
    u._mrn_request_q, u._mrn_response_q = queue.Queue(), queue.Queue()
    for _ in texts: u._mrn_response_q.put(None)       # Skip, for every prompt
    u._do_check_files()
    return u, asked

good = [FACE, CARD, NOTE] * 4
u, asked = run(good)
check("every first scan is a facesheet: nothing asked, Check Files completes",
      not asked and u.check_files_complete)
# patient 2's insurance card is missing: from patient 3 on, the groups shift
missing = [FACE, CARD, NOTE, FACE, NOTE, FACE, CARD, NOTE, FACE, CARD, NOTE, FACE]
u, asked = run(missing)
check("a scan missing: asked to stop, naming the first odd scan",
      len(asked) == 1 and "scan_06.pdf should be a facesheet" in asked[0][1] and asked[0][2]["default"] == "yes")
check("…stopped before anything else: Check Files not complete, no run follows",
      not u.check_files_complete and not u._start_after_check)
u, asked = run(missing, answer=False)
check("…the user can choose to go on", len(asked) == 1 and u.check_files_complete)
u, asked = run([CARD, CARD, NOTE] * 4)
check("no first scan looks like a facesheet (unreadable scans): not judged, nothing asked", not asked)
u, asked = run([FACE, CARD, NOTE, CARD, CARD, NOTE])
check("only 2 patients: too few to judge", not asked)
print("\nALL PASS" if ok else "\nSOME FAILED")
