"""Startup log: short instructions; 'Start Processing' hint 5 s after the SIS sign-in message."""
import os, sys, types, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
u.logs = []; u.log = u.logs.append
u.show_startup_instructions()
text = "\n".join(u.logs)
check("short welcome: ready, then what to do (no ===== lines)",
      u.logs == ["Medical Records Upload is ready.",
                 "Choose Records or Pathology, pick the folder of scans with Browse, then click Start Processing."]
      and "=====" not in text)
check("no TIP, HOW TO USE, or STEP lines", not any(w in text for w in ("TIP:", "HOW TO USE", "STEP ", "Test Mode")))

# Opening Chrome: the sign-in message, then the Start hint scheduled 5 s later
later = []
u.root = types.SimpleNamespace(after=lambda ms, fn: later.append((ms, fn)))
u.url_entry = types.SimpleNamespace(get=lambda: "https://example.test/")
m.webdriver.Chrome = lambda options=None: types.SimpleNamespace(get=lambda url: None)
u.driver = None
u._ui = lambda f, *a, **k: f(*a, **k)
u._profile_in_use = lambda: False
def open_and_wait():
    u.open_browser()
    t = getattr(u, "_browser_thread", None)
    if t: t.join(10)
u.logs.clear()
open_and_wait()
check("sign-in message logged right away", "Please log in to SIS Complete, Switch to Nursing Mode" in u.logs)
check("Start hint not logged yet", not any("Start Processing" in l for l in u.logs))
check("Start hint scheduled 5 seconds later", len(later) == 1 and later[0][0] == 5000)
later[0][1]()
check("after 5 s: \"Click 'Start Processing' to begin\" (and it runs Check Files first)",
      u.logs[-1] == "Click 'Start Processing' to begin (it runs Check Files first if needed)")

# Chrome fails to open: no Start hint
later.clear()
def boom(options=None): raise RuntimeError("chrome missing")
m.webdriver.Chrome = boom
m.messagebox.showerror = lambda *a, **k: None
u.driver = None; u._browser_thread = None
open_and_wait()
check("Chrome failed to open -> no Start hint scheduled", not later)
print("\nALL PASS" if ok else "\nSOME FAILED")
