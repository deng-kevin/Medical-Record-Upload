"""Show in SIS (run results) never drives Chrome at the same time as a run, Check
Files or Close Unclosed Cases: those wait until it has opened its chart."""
import os, sys, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

class Root:
    """root.after, run by hand: tick() runs what is due."""
    def __init__(s): s.due = []
    def after(s, ms, fn): s.due.append(fn)
    def tick(s):
        due, s.due = s.due, []
        for fn in due: fn()

u = U.__new__(U)
u.logs = []; u.log = u.logs.append
u.root = Root()
ran = []
check("nothing showing: goes ahead at once", u._after_show_in_sis(lambda: ran.append(1)) is False and not ran)

u._showing_in_sis = True
check("Show in SIS still opening a chart: waits", u._after_show_in_sis(lambda: ran.append("start")) is True)
check("…and says so once", sum("Show in SIS is still opening" in l for l in u.logs) == 1)
u.root.tick(); u.root.tick()
check("…still waiting while it is busy", ran == [] and u.root.due)
u._after_show_in_sis(lambda: ran.append("again"))     # clicked again meanwhile
check("…a second click doesn't log again", sum("Show in SIS is still opening" in l for l in u.logs) == 1)
u._showing_in_sis = False
u.root.tick()
check("once it has finished, what was clicked runs", ran == ["start", "again"])
check("…and nothing is left waiting", not u.root.due)

# The entry points ask first (a run, Check Files, Close Unclosed Cases).
import inspect
for name in ("start_processing", "check_files", "_close_unclosed_cases"):
    src = inspect.getsource(getattr(U, name))
    check(f"{name} waits for Show in SIS", "_after_show_in_sis(" in src)
print("\nALL PASS" if ok else "\nSOME FAILED")
