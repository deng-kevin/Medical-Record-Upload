"""Errors inside the window's buttons and timers are logged and shown (Tk's own
handler prints to a console the shortcut doesn't have: the click did nothing).
A folder that is gone is said plainly at Check Files and Start."""
import io, os, sys, time, types, tempfile, tkinter as tk, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
A = sys.modules["uploader.app"]
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

boxes = []
A.messagebox.showerror = lambda *a, **k: boxes.append(a)
root = tk.Tk(); root.withdraw()
u = U.__new__(U)
u.logs = []; u.log = u.logs.append
u._log_file = io.StringIO()
root.report_callback_exception = u._on_callback_error
def broken():
    raise ValueError("made-up failure")
b = tk.Button(root, command=broken)
b.invoke()
check("an error in a button is shown in a box", len(boxes) == 1 and "made-up failure" in boxes[0][1])
check("…and logged, with the full details in the log file",
      any("ValueError: made-up failure" in l for l in u.logs) and "Traceback" in u._log_file.getvalue())
b.invoke(); b.invoke()
check("repeats within 5 s: logged, but no flood of boxes", len(boxes) == 1 and len(u.logs) == 3)
fired = []
root.after(10, broken); root.after(30, lambda: fired.append(1))
t = time.time()
while not fired and time.time() - t < 3:
    root.update(); time.sleep(0.01)
check("an error in a timer doesn't stop the window", fired == [1])

# An error no one caught in a background thread: logged in full and shown (it used
# to vanish: Python prints it to a console the shortcut doesn't have).
import threading
boxes.clear(); u.logs.clear(); u._last_error_box = 0
u._ui = lambda fn, *a, **k: fn(*a, **k)
old_hook = threading.excepthook
threading.excepthook = u._on_thread_error
def crash():
    raise KeyError("made-up thread failure")
th = threading.Thread(target=crash, name="Check Files"); th.start(); th.join()
threading.excepthook = old_hook
check("an error in a background thread is logged, naming the task",
      any("ERROR in a background task (Check Files): KeyError" in l for l in u.logs))
check("…with the full details in the log file, and shown in a box",
      "made-up thread failure" in u._log_file.getvalue().split("Traceback")[-1] and len(boxes) == 1)
check("the program sets it up at start", "threading.excepthook = self._on_thread_error"
      in open(sys.modules["uploader.app"].__file__, encoding="utf-8").read())
root.destroy()

# Check Files failing outright: the error's first line and where it happened in the
# window's log, the full traceback in the log file only.
class _V:
    def __init__(s, v): s.v = v
    def get(s): return s.v
u = U.__new__(U)
u.logs = []; u.log = u.logs.append
u._log_file = io.StringIO()
u.mode, u.test_mode = _V("Records"), _V(False)
u._check_folder = os.path.join(tempfile.mkdtemp(), "gone")
u._ui = lambda *a, **k: None
u._do_check_files()
check("Check Files error: its first line in the log", any(l.startswith("ERROR in Check Files:") for l in u.logs))
check("…and where it happened (this program's own lines)",
      any(l.strip().startswith("Where:") and "check_files.py" in l for l in u.logs))
check("…full traceback in the log file only", "Traceback" not in "".join(u.logs))
u._log_file_only("Traceback (most recent call last):\n  made-up\n")
check("_log_file_only writes the file, not the window", "made-up" in u._log_file.getvalue()
      and not any("made-up" in l for l in u.logs))

boxes.clear()
gone = os.path.join(tempfile.mkdtemp(), "unplugged")
u = U.__new__(U)
u.logs = []; u.log = u.logs.append
u.batch_folder = gone
u._start_after_check = True
started = []
u._reading_tools_ready = lambda: started.append("tools") or True
u.check_files()
check("Check Files on a folder that is gone: told plainly, nothing starts",
      boxes and "Folder not found" in boxes[0][0] and not started and not u._start_after_check)
u.batch_folder = tempfile.mkdtemp()
check("a folder that is there: no message", u._folder_missing() is False and len(boxes) == 1)
print("\nALL PASS" if ok else "\nSOME FAILED")
