"""Only one copy of the program runs: a second start finds the first (by its
Windows mutex) and brings its window forward instead of opening another one.
Uses a test mutex name and a test window, so an open copy of the real program
doesn't matter and nothing opens Chrome."""
import os, sys, time, subprocess, textwrap
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
SCRIPT = os.path.abspath(SCRIPT)
sys.stdout.reconfigure(encoding="utf-8")
ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

NAME = f"Local\\MRU_test_{os.getpid()}"
LOAD = textwrap.dedent(f"""
    import importlib.util, sys
    spec = importlib.util.spec_from_file_location("u", {SCRIPT!r})
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    sys.excepthook = sys.__excepthook__
    m._MUTEX_NAME = {NAME!r}
""")
first = subprocess.Popen([sys.executable, "-I", "-c", LOAD + textwrap.dedent("""
    import tkinter as tk
    print("first:", m._already_running(), flush=True)
    root = tk.Tk(); root.title(m._TITLE_START + " — test copy"); root.geometry("300x80")
    root.after(9000, root.destroy); root.mainloop()
""")], stdout=subprocess.PIPE, text=True, env=dict(os.environ, MRU_NO_ERROR_DIALOG="1"))
line = first.stdout.readline().strip()
check("the first copy starts (no other copy holds the name)", line == "first: False")
time.sleep(1.5)                                     # its window is up
second = subprocess.run([sys.executable, "-I", "-c", LOAD + textwrap.dedent("""
    print("second:", m._already_running(), m._bring_forward_running_copy())
""")], capture_output=True, text=True, env=dict(os.environ, MRU_NO_ERROR_DIALOG="1"), timeout=60)
check("a second copy sees the first is running, and finds its window",
      second.stdout.strip() == "second: True True")
first.kill(); first.wait()
time.sleep(0.5)
third = subprocess.run([sys.executable, "-I", "-c", LOAD + 'print("third:", m._already_running())'],
                       capture_output=True, text=True, env=dict(os.environ, MRU_NO_ERROR_DIALOG="1"), timeout=60)
check("once the first copy has ended, the program starts again normally",
      third.stdout.strip() == "third: False")
print("\nALL PASS" if ok else "\nSOME FAILED")
