"""Windows doesn't sleep during a run or Check Files, and may again afterwards."""
import os, sys, types, importlib.util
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

calls = []
A.ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(
    kernel32=types.SimpleNamespace(SetThreadExecutionState=calls.append)))
class B(dict):
    def config(self, **k): pass
u = U.__new__(U)
u.start_btn, u.stop_btn, u.check_btn = B(), B(), B()
u._paint_run_buttons = lambda: None
AWAKE, NORMAL = 0x80000001, 0x80000000
u._set_checking_state(True)
check("Check Files starts: the PC stays awake", calls == [AWAKE])
u._set_checking_state(False); u._set_processing_state(True)
check("Check Files ends and the run starts: still awake", calls == [AWAKE, NORMAL, AWAKE])
u._set_processing_state(True)
check("no repeated requests", calls == [AWAKE, NORMAL, AWAKE])
u._set_processing_state(False)
check("run ends: sleep allowed again", calls[-1] == NORMAL)
u._set_checking_state(True); u._set_processing_state(True); u._set_checking_state(False)
check("run still going after Check Files' state clears: stays awake", calls[-1] == AWAKE)

# The mode can't be switched while a run or Check Files is going.
class Radio:
    def __init__(self): self.flags = set()
    def state(self, spec):
        for f in spec:
            self.flags.discard("disabled") if f.startswith("!") else self.flags.add(f)
u._mode_radios = [Radio(), Radio()]
u.browse_btn = Radio()
u._set_processing_state(False); u._set_checking_state(False)
check("idle: mode buttons enabled", all("disabled" not in r.flags for r in u._mode_radios))
u._set_checking_state(True)
check("Check Files: mode buttons locked", all("disabled" in r.flags for r in u._mode_radios))
check("Check Files: folder Browse locked too", "disabled" in u.browse_btn.flags)
u._set_processing_state(True); u._set_checking_state(False)
check("run after Check Files: still locked", all("disabled" in r.flags for r in u._mode_radios))
u._set_processing_state(False)
check("run over: unlocked", all("disabled" not in r.flags for r in u._mode_radios)
      and "disabled" not in u.browse_btn.flags)
print("\nALL PASS" if ok else "\nSOME FAILED")
