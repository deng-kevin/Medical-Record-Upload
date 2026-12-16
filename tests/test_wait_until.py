"""_wait_until: returns soon after proof, never later than the old fixed pause."""
import os, sys, time, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)
t0 = time.time()
w = u._wait_until(lambda: time.time() - t0 > 0.3, 1.5, settle=0.2)
check(f"proof at 0.3 s + 0.2 s settle: {w:.2f}s (was 1.5)", 0.45 <= w <= 0.75)
w = u._wait_until(lambda: False, 1.0)
check(f"no proof: the old pause, no more ({w:.2f}s)", 0.98 <= w <= 1.15)
def boom(): raise RuntimeError("page changing")
w = u._wait_until(boom, 0.5)
check(f"errors while the page changes count as 'not yet' ({w:.2f}s)", 0.48 <= w <= 0.65)
t0 = time.time()
w = u._wait_until(lambda: time.time() - t0 > 0.9, 1.0, settle=0.3)
check(f"proof near the limit: the settle is cut to stay within it ({w:.2f}s)", w <= 1.12)
print("\nALL PASS" if ok else "\nSOME FAILED")
