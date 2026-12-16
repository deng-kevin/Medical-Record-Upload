"""Records with a file count that isn't a multiple of 3: asked once, in Check
Files before any reading (No is the default); the run doesn't ask again."""
import os, sys, types, tempfile, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
R = sys.modules["uploader.records"]
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

folder = tempfile.mkdtemp(prefix="uneven_")
for i in range(7):
    open(os.path.join(folder, f"scan_{i:02d}.pdf"), "wb").close()
asked = []
answer = {"v": False}
def askyesno(title, text, **k):
    asked.append((title, text, k)); return answer["v"]
R.messagebox.askyesno = askyesno

def make():
    u = U.__new__(U)
    u.logs = []; u.log = u.logs.append
    u.batch_folder = folder
    u.mode = types.SimpleNamespace(get=lambda: "Records")
    u._reading_tools_ready = lambda: True
    u.tesseract_entry = types.SimpleNamespace(get=lambda: "")
    u.check_status_label = types.SimpleNamespace(config=lambda **k: None)
    u.root = types.SimpleNamespace(after=lambda *a: None)
    u.started = []
    u._set_checking_state = lambda a: u.started.append(a)
    u._do_check_files = lambda: None
    u._start_after_check = True
    return u

u = make(); u.check_files()
check("7 scans: asked before reading, with the danger explained and No as default",
      len(asked) == 1 and "7 scans" in asked[0][1] and "wrong chart" in asked[0][1]
      and asked[0][2].get("default") == "no")
check("answer No: Check Files doesn't start, and no run follows",
      not u.started and not u._start_after_check and any("not a multiple of 3" in l for l in u.logs))

asked.clear(); answer["v"] = True
u = make(); u.check_files()
check("answer Yes: Check Files starts", u.started == [True] and u._uneven_ok == (folder, 7))

# the run: no second question for the same folder and count
asked.clear()
u.driver = object()
u._ui_wait = lambda f, *a, **k: f(*a, **k)
u._ui = lambda f, *a, **k: None
class Past(BaseException): pass          # not caught by the run's own error handling
def past(): raise Past()
u._next_run = past
try:
    u.process_batch()
except Past:
    pass
check("the run after that Check Files doesn't ask again", not asked)
u._uneven_ok = None
try:
    u.process_batch()
except Past:
    pass
check("a run without that answer still asks", len(asked) == 1)

for i in range(7, 9):
    open(os.path.join(folder, f"scan_{i:02d}.pdf"), "wb").close()
asked.clear()
u = make(); u.check_files()
check("9 scans: nothing asked", not asked and u.started == [True])
print("\nALL PASS" if ok else "\nSOME FAILED")
