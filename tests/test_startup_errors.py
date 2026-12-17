"""Startup safety net: an error while starting is saved and shown, never silent."""
import io, os, sys, subprocess, tempfile, shutil, importlib.util, types
here = os.path.dirname(os.path.abspath(__file__))
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

src = open(SCRIPT, encoding="utf-8").read()
check("safety net is installed before any other import",
      src.index("_sys.excepthook = _report_fatal_error") < src.index("\nimport os\n") < src.index("\nfrom uploader."))

# 1. Real pythonw (no console), a package that is missing -> error file written
pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
tmp = tempfile.mkdtemp(prefix="startuptest_")
broken = src.replace("\nfrom uploader.shared import", "\nimport package_that_is_not_installed_xyz\nfrom uploader.shared import", 1)
assert broken != src
script = os.path.join(tmp, "medical_records_uploader.py")
open(script, "w", encoding="utf-8").write(broken)
env = dict(os.environ, MRU_NO_ERROR_DIALOG="1")
exe = pythonw if os.path.exists(pythonw) else sys.executable
subprocess.run([exe, script], env=env, timeout=60)
err = os.path.join(tmp, "data", "logs", "startup_error.txt")
text = open(err, encoding="utf-8").read() if os.path.exists(err) else ""
check("missing package under pythonw -> data/logs/startup_error.txt written", "package_that_is_not_installed_xyz" in text)
check("the file says which Python was used", "Python " in text and ".exe" in text)

# 2. The message box: text, and the hint for a missing package
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
shown = []
import ctypes
real = ctypes.windll
ctypes.windll = types.SimpleNamespace(user32=types.SimpleNamespace(
    MessageBoxW=lambda h, text, title, flags: shown.append((text, title, flags))))
os.environ.pop("MRU_NO_ERROR_DIALOG", None)
real_stderr = sys.stderr
sys.stderr = None                    # as under pythonw (the shortcut): no console
try:
    raise ModuleNotFoundError("No module named 'selenium'")
except ModuleNotFoundError as e:
    m._report_fatal_error(type(e), e, e.__traceback__)
finally:
    sys.stderr = real_stderr
# From a console (python.exe, a test): printed there, no box that would hang unseen.
console = io.StringIO()
sys.stderr = console
try:
    try:
        raise ValueError("made-up console error")
    except ValueError as e:
        m._report_fatal_error(type(e), e, e.__traceback__)
finally:
    sys.stderr = real_stderr
boxes_after_pipe = len(shown)
# A console window (a double-clicked .py) closes when the program ends: box too.
class Tty(io.StringIO):
    def isatty(self):
        return True
tty = Tty()
sys.stderr = tty
try:
    try:
        raise ValueError("made-up console error")
    except ValueError as e:
        m._report_fatal_error(type(e), e, e.__traceback__)
finally:
    sys.stderr = real_stderr
ctypes.windll = real
check("output to a pipe or file (scripts, tests): printed, and no box waits for a click",
      "made-up console error" in console.getvalue() and boxes_after_pipe == 1)
check("a console window (double-clicked .py): printed AND the box, as it closes at exit",
      "made-up console error" in tty.getvalue() and len(shown) == 2)
check("a message box is shown with the error and where it was saved",
      shown and "could not start" in shown[0][0] and "selenium" in shown[0][0] and "startup_error.txt" in shown[0][0])
check("missing package -> the box says how to fix it", shown and "setup.bat" in shown[0][0])
check("normal import of the program is unaffected", hasattr(m, "MedicalRecordsUploader"))

# The real program folder's data/logs/startup_error.txt was written by part 2; remove it.
real_err = os.path.join(os.path.dirname(os.path.abspath(SCRIPT)), "data", "logs", "startup_error.txt")
if os.path.exists(real_err) and any(
        made_up in open(real_err, encoding="utf-8").read()
        for made_up in ("No module named 'selenium'", "made-up console error")):
    os.remove(real_err)
shutil.rmtree(tmp, ignore_errors=True)
print("\nALL PASS" if ok else "\nSOME FAILED")
