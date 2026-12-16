"""Background pre-read: the folder's scans are read while you sign in, and
Check Files takes those readings instead of reading again."""
import io, os, sys, time, queue, types, tempfile, threading, importlib.util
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

folder = tempfile.mkdtemp(prefix="preread_")
for i in range(6):
    open(os.path.join(folder, f"scan_{i:02d}.pdf"), "wb").close()
paths = [os.path.join(folder, f"scan_{i:02d}.pdf") for i in range(6)]

def make(mode="Pathology", slow=0.0, gate=None):
    u = U.__new__(U)
    u.logs = []; u.log = u.logs.append
    u.batch_folder = folder
    u.mode = types.SimpleNamespace(get=lambda: mode)
    u._processed_files = set()
    u._find_tesseract = lambda: r"C:\tess\tesseract.exe"
    u._ocr_workers = lambda: 2
    u._check_stop = False
    u.reads = []
    def read(md, path):
        if gate: gate.wait(5)
        time.sleep(slow)
        u.reads.append(path)
        u.__dict__.setdefault("_ocr_stories", {})[path] = {"file": os.path.basename(path)}
        return {"result": f"R{len(u.reads)}", "date": None, "report_date": None, "raw": "", "lines": ["x"]}
    u._read_scan = read
    return u
def wait_done(u, n, timeout=10):
    t = time.time()
    while time.time() - t < timeout:
        if len(u.__dict__.get("_preread", {})) >= n and not u.__dict__.get("_preread_busy"):
            return True
        time.sleep(0.02)
    return False

if os.environ.get("PREREAD_CLOSE_CHILD"):
    # Child process: the window is closed while the pre-read still has scans queued.
    import subprocess
    u = make(slow=1.5)
    u._save_settings = lambda: None
    u.driver = None
    u._log_file = io.StringIO()
    u.root = types.SimpleNamespace(destroy=lambda: None)
    u._start_preread()
    time.sleep(0.3)
    u._on_close()
    sys.exit(0)          # as after the window closes: the program should end now

u = make()
u._start_preread()
check("every scan is read in the background", wait_done(u, 6) and sorted(u.reads) == paths)
check("…and the user is told, briefly", any("in the background" in l for l in u.logs))
check("…the first time, while you sign in", any("while you sign in" in l for l in u.logs))
u._ocr_stories = {}                      # Check Files clears the stories
u._tesseract_cmd = r"C:\tess\tesseract.exe"
got = [u._scan_one("Pathology", p) for p in paths]
check("Check Files takes the readings, reading nothing again", len(u.reads) == 6 and all(got))
check("the OCR debug stories come back with them", all(p in u._ocr_stories for p in paths))
check("each reading is used once", not u._preread)
check("a second Check Files reads again", u._scan_one("Pathology", paths[0]) and len(u.reads) == 7)

u = make(); u._start_preread(); wait_done(u, 6)
with open(paths[1], "ab") as f: f.write(b"rescanned")      # a changed scan is read again later
u.logs.clear(); u._start_preread(); wait_done(u, 6); time.sleep(0.2)
check("a later background read doesn't mention signing in again",
      any("new scan(s) in the background" in l for l in u.logs)
      and not any("sign in" in l for l in u.logs))

u = make(); u._start_preread(); wait_done(u, 6)
u._tesseract_cmd = r"C:\tess\tesseract.exe"
with open(paths[2], "ab") as f: f.write(b"rescanned")
u._scan_one("Pathology", paths[2])
check("a scan changed since it was read is read again", u.reads.count(paths[2]) == 2)
u._tesseract_cmd = r"C:\other\tesseract.exe"
u._scan_one("Pathology", paths[3])
check("another Tesseract: read again", u.reads.count(paths[3]) == 2)

u = make(); u._processed_files = {paths[0], paths[1]}
u._start_preread(); wait_done(u, 4)
check("scans already uploaded are not read", paths[0] not in u.reads and len(u.reads) == 4)
u = make(mode="Records"); u._start_preread(); wait_done(u, 2)
check("Records: only the facesheets (1st of 3) are read", sorted(u.reads) == [paths[0], paths[3]])

gate = threading.Event()
u = make(gate=gate); u._start_preread(); time.sleep(0.2)
u._stop_preread(); gate.set(); time.sleep(0.5)
check("Check Files starting: the pre-read takes no new files (those under way finish)",
      len(u.reads) == 2)
u._tesseract_cmd = r"C:\tess\tesseract.exe"
gate2 = threading.Event()
u = make(gate=gate2, slow=0.3); u._start_preread(); time.sleep(0.1)
u._stop_preread(); u._tesseract_cmd = r"C:\tess\tesseract.exe"
gate2.set()
t = time.time(); got = u._scan_one("Pathology", paths[0])
check("a scan being read when Check Files needs it: waited for, not read twice",
      got and u.reads.count(paths[0]) == 1)

u = make(); u._run_active = True; u._start_preread(); time.sleep(0.2)
check("no pre-read while a run is going", not u.reads)
u = make(); u._find_tesseract = lambda: None; u._start_preread(); time.sleep(0.2)
check("no Tesseract: no pre-read (Check Files will say so)", not u.reads)
# ── the mode looks wrong: asked once ──
def kinds(u, raws):
    it = iter(raws)
    def read(md, path):
        u.reads.append(path)
        return {"result": None, "date": None, "report_date": None, "raw": next(it, ""), "lines": []}
    u._read_scan = read
PATH_TEXT = "Surgical Pathology Report  Specimen: skin  Diagnosis: ..."
FACE_TEXT = "Patient Information  Insurance: ...  Guarantor: ...  Emergency Contact: ..."
asked = []
def run(mode, raws, files=6):
    for f in os.listdir(folder): os.remove(os.path.join(folder, f))
    for i in range(files): open(os.path.join(folder, f"scan_{i:02d}.pdf"), "wb").close()
    u = make(mode=mode); kinds(u, raws); asked.clear()
    u._ui = lambda f, *a, **k: asked.append(a)
    u._start_preread(); wait_done(u, len(raws)); time.sleep(0.3)
    return u
run("Records", [PATH_TEXT] * 2, files=6)
check("Records mode, scans are Pathology reports: asked to switch", asked == [("Records", "Pathology", folder)])
run("Pathology", [FACE_TEXT, "", "MRN 123", FACE_TEXT, "", "MRN 456"])
check("Pathology mode, scans are a Records folder: asked to switch",
      len(asked) == 1 and asked[0][1] == "Records")
run("Pathology", [PATH_TEXT] * 6)
check("the mode is right: nothing asked", not asked)
run("Records", [FACE_TEXT, PATH_TEXT], files=6)
check("mixed signals: nothing asked", not asked)
run("Records", [PATH_TEXT] * 9, files=27)
check("many scans read side by side: asked only once", len(asked) == 1)
u = U.__new__(U)
u.batch_folder = folder; u.logs = []; u.log = u.logs.append
u.mode = types.SimpleNamespace(get=lambda: "Pathology", set=lambda v: None)
check("the question is dropped when the mode was changed meanwhile",
      u._suggest_mode("Records", "Pathology", folder) is None and not u.logs)
switched = []
u.mode = types.SimpleNamespace(get=lambda: "Records", set=switched.append)
for busy in ("_checking", "_run_active"):
    setattr(u, busy, True)
    u._suggest_mode("Records", "Pathology", folder)
    check(f"no mode question while {busy[1:].replace('_', ' ')} (the mode never changes under it)",
          not switched and not u.logs)
    setattr(u, busy, False)

import subprocess
t = time.time()
subprocess.run([sys.executable, "-I", os.path.abspath(__file__), SCRIPT],
               env=dict(os.environ, PREREAD_CLOSE_CHILD="1"), timeout=60)
took = time.time() - t
check(f"closing the window during the pre-read ends the program promptly ({took:.1f}s, not ~5s)", took < 3.5)
print("\nALL PASS" if ok else "\nSOME FAILED")
