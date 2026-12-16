"""The pause-between-patients box takes typed text. Whatever is in it, the run
gets a number from 0 to 30 and never stops over it (before: an empty box or a
letter raised an error in the middle of the run)."""
import os, sys, tkinter as tk, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

root = tk.Tk(); root.withdraw()
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
u.pause_between = tk.IntVar(root, value=0)
u._settings = {"pause_between": 4}
def typed(text):
    root.globalsetvar(str(u.pause_between), text)
    return u._pause_secs()
check("a number is used as typed", typed("7") == 7)
check("empty box: the last saved value", typed("") == 4)
check("letters: the last saved value", typed("abc") == 4)
check("a decimal is rounded down", typed("2.9") == 2)
check("over 30: 30", typed("999") == 30)
check("below 0: 0", typed("-5") == 0)
u._settings = {}
check("nothing saved yet and the box is empty: 0", typed("") == 0)
u._settings = {"pause_between": "x"}
check("a broken saved value: 0", typed("") == 0)
root.destroy()
print("\nALL PASS" if ok else "\nSOME FAILED")
