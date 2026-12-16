"""Check Files reads several scans at once: results stay with the right file,
the log shows each file in one piece and in folder order, and Stop still works."""
import io, os, re, sys, time, queue, types, tempfile, threading, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

folder = tempfile.mkdtemp(prefix="parallel_")
names = [f"p_{i:03d}.pdf" for i in range(1, 7)]
for n in names:
    open(os.path.join(folder, n), "wb").close()
# Made-up reports. p_001 is slow, so the files after it finish first.
REPORTS = {
    "p_001.pdf": ("Alpha, Ann 01/01/1950", "02/01/2026", 0.8),
    "p_002.pdf": ("Bravo, Ben 02/02/1951", "02/02/2026", 0.05),
    "p_003.pdf": (None,                    "02/03/2026", 0.05),
    "p_004.pdf": ("Delta, Dee 04/04/1953", "02/04/2026", 0.3),
    "p_005.pdf": ("Echo, Eve 05/05/1954",  "02/05/2026", 0.05),
    "p_006.pdf": ("Fox, Fay 06/06/1955",   "02/06/2026", 0.05),
}

def make(workers=3):
    u = U.__new__(U)
    u._log_file, u._log_q, u._timing = io.StringIO(), queue.Queue(), None
    u._on_main_thread = lambda: False            # every line goes through the queue, in order
    u.batch_folder = u._check_folder = folder
    u.mode = types.SimpleNamespace(get=lambda: "Pathology")
    u.test_mode = types.SimpleNamespace(get=lambda: False)
    u.mrn_cache, u.dos_cache, u.date_collected_cache, u.report_date_cache = {}, {}, {}, {}
    u._processed_files, u._check_stop, u._ocr_stories = set(), False, {}
    u._ocr_workers = lambda: workers
    u._sis_ready = lambda: False
    u._write_ocr_debug = lambda: None
    u._ui = lambda f, *a, **k: None
    u._set_checking_state = lambda active: None
    u.check_status_label = types.SimpleNamespace(config=lambda **k: None)
    u._dialog_polling_active = True
    u.reads = []
    def search(fp):
        name = os.path.basename(fp)
        u.reads.append(name)
        ss, _date, delay = REPORTS[name]
        u._last_ocr_text_raw = f"OCR TEXT OF {name}"
        u._structured_report_date = _date
        u.log(f"    reading {name}")
        time.sleep(delay)                        # other files are read meanwhile
        return ss
    def collected():                             # reads this thread's own OCR text
        name = re.search(r"p_\d+\.pdf", u._last_ocr_text_raw).group(0)
        return REPORTS[name][1]
    u._pathology_search_from_pdf = search
    u._extract_date_collected = collected
    u.asked = []
    class Ask:
        def put(q, item): u.asked.append(item)
    u._mrn_request_q = Ask()
    u._mrn_response_q = types.SimpleNamespace(get=lambda: None)     # Skip
    return u

def log_lines(u):
    out = []
    while not u._log_q.empty():
        out.append(u._log_q.get()[0].split("] ", 1)[1].rstrip("\n"))
    return out

if os.environ.get("PARALLEL_CLOSE_CHILD"):
    # Child process: the window is closed while Check Files is still reading.
    for n in names:
        REPORTS[n] = (REPORTS[n][0], REPORTS[n][1], 1.0)
    u = make(workers=1)
    # A real Tk variable, as in the program: a reading thread that asks it for
    # the mode waits for the window's thread, and after closing it would wait
    # forever (the program never ended). Fakes don't show that.
    # The window's event loop runs, and the window is closed from inside it,
    # as when the X is clicked.
    import tkinter as tk
    root = tk.Tk(); root.withdraw()
    u.mode = tk.StringVar(root, "Pathology")
    u._save_settings = lambda: None
    u.driver = None
    u.root = root
    root.after(0, lambda: threading.Thread(target=u._do_check_files, daemon=True).start())
    root.after(400, u._on_close)
    root.mainloop()
    sys.exit(0)      # as after the window closes: the program should end now

u = make()
t = time.time(); u._do_check_files(); took = time.time() - t
lines = log_lines(u)
heads = [i for i, l in enumerate(lines) if re.match(r"  \[\d/6\]", l)]
check("read side by side: faster than one after another", took < 1.2)
check("log says how many files are read at once", "Reading 3 files at a time" in lines)
check("files listed in folder order, 1 to 6", [lines[i][3] for i in heads] == list("123456"))
check("each file's own lines sit right under its heading",
      all(lines[i + 1] == f"    reading {names[n]}" for n, i in enumerate(heads)))
want = {os.path.join(folder, n): r[0] for n, r in REPORTS.items() if r[0]}
check("every name/DOB stays with its own file", u.mrn_cache == want)
check("every date stays with its own file (no mix-up between threads)",
      u.date_collected_cache == {os.path.join(folder, n): r[1] for n, r in REPORTS.items()}
      and u.report_date_cache == u.date_collected_cache)
story = u._ocr_stories[os.path.join(folder, "p_004.pdf")]
check("OCR debug evidence is the file's own text", story["evidence"][:1] == ["OCR TEXT OF p_004.pdf"])
check("unreadable file is asked about after the scan, with its own OCR text",
      len(u.asked) == 1 and u.asked[0][0] == "p_003.pdf" and u.asked[0][2] == "OCR TEXT OF p_003.pdf")
check("log holding is switched off after the scan", getattr(u._held_log(), "lines", None) is None)

# Stop after the first file: the files not yet started are never read
u = make(workers=1)
orig = u._pathology_search_from_pdf
def stop_after_first(fp):
    r = orig(fp); u._check_stop = True; return r
u._pathology_search_from_pdf = stop_after_first
u._do_check_files()
lines = log_lines(u)
check("Stop: no further files read once stopped", u.reads == ["p_001.pdf"])
check("Stop: Check Files reports it was stopped", any("Check Files stopped by user" in l for l in lines))

# Closing the window during Check Files: the program ends after the file being
# read, instead of reading every file left in the queue (six 1-second files)
import subprocess
t = time.time()
subprocess.run([sys.executable, os.path.abspath(__file__), SCRIPT],
               env=dict(os.environ, PARALLEL_CLOSE_CHILD="1"), timeout=60)
took = time.time() - t
check(f"closing the window ends the program promptly ({took:.1f}s, not ~6s)", took < 3.5)

# The real number of readers on this computer
n = U._ocr_workers()
check(f"readers on this computer: {n} (one per core, one core kept free, at most 3)",
      n == max(1, min(3, (os.cpu_count() or 2) - 1)))
print("\nALL PASS" if ok else "\nSOME FAILED")
