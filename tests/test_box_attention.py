"""Every message box brings the window back first: during a run the window is
often minimized, and a question waited there unseen while the run stood still."""
import os, sys, threading, tkinter as tk, importlib.util
from tkinter import messagebox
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

saved = {n: getattr(messagebox, n) for n in U._BOX_FUNCS}
seen = []
for n in U._BOX_FUNCS:      # stand-ins that note the window's state when the box opens
    setattr(messagebox, n, lambda *a, _n=n, **k: seen.append((_n, root.state())) or True)
try:
    root = tk.Tk(); root.geometry("300x200")
    u = U.__new__(U)
    u.root = root; u._main_thread = threading.current_thread()
    attention = []
    real_get = u._get_attention
    u._get_attention = lambda win=None, sound=True: attention.append(sound) or real_get(win, sound)
    u._boxes_get_attention()
    u._boxes_get_attention()            # twice (a second window): no double wrapping
    root.update(); root.iconify(); root.update()
    answer = messagebox.askyesno("Signed out", "Sign in again?")
    root.update()
    check("minimized window: restored before the box opens", seen[-1] == ("askyesno", "normal"))
    check("…with the taskbar flash but no extra beep (the box makes its own sound)", attention == [False])
    check("the box's answer comes through", answer is True)
    for n in U._BOX_FUNCS:
        check(f"{n} is covered", getattr(getattr(messagebox, n), "_gets_attention", False))
    root.deiconify(); root.update(); root.focus_force(); root.update()
    attention.clear()
    if root.focus_displayof() is not None:
        messagebox.showinfo("x", "y")
        check("window in front already: left as it is", attention == [])
    out = []
    t = threading.Thread(target=lambda: out.append(u._attention_before_box()))
    t.start(); t.join(2)
    check("never touches the window from another thread", not t.is_alive() and attention == [])
    root.destroy()
finally:
    for n, f in saved.items():
        setattr(messagebox, n, f)
print("\nALL PASS" if ok else "\nSOME FAILED")
