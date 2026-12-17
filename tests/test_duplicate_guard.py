"""Duplicate guard: a scan already on the case (same file name AND type) is not uploaded again."""
import os, sys, types, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def set_everywhere(name, value):
    """Replace a module-level name in the program and in every part of the uploader package."""
    for mm in [m] + [v for k, v in sorted(sys.modules.items()) if k.startswith("uploader.")]:
        if hasattr(mm, name):
            setattr(mm, name, value)
U = m.MedicalRecordsUploader

class Row:
    def __init__(s, t): s.text = t
class El:
    text = ""
    def click(self): pass
    def send_keys(self, *a): pass
    def is_displayed(self): return True
    def get_attribute(self, n): return "panel-collapse collapse in"
    def find_element(self, *a): return El()
    def find_elements(self, *a): return []
class Driver:
    def __init__(s, rows): s.rows = rows
    def find_element(self, *a): return El()
    def find_elements(s, by, sel):
        if "ancestor::tr" in sel: return [Row(t) for t in s.rows]
        return [El()]
    def execute_script(self, *a): return None
class Var:
    def __init__(s, v): s.v = v
    def get(s): return s.v

def run(rows):
    u = U.__new__(U)
    u.driver = Driver(rows); u.logs = []; u.log = u.logs.append
    u._uploaded_parts, u._path_uploaded = {}, {}
    u.auto_close_case = Var(False)
    for name in ("_dismiss_blockers", "_dismiss_attachment_modal"):
        setattr(u, name, lambda *a, **k: None)
    u._find_search_box = lambda w: El()
    u._click_search_result = lambda w, s, dob=None: True
    u._chart_conflicts_with_mrn = lambda mrn: False
    u._find_panel_by_date = lambda d, closest_fallback=False: El()
    u._note_failure = lambda step: None
    m.time.sleep = lambda s: None
    set_everywhere("WebDriverWait", lambda d, t, **kw: types.SimpleNamespace(until=lambda c: El()))
    uploaded = []
    u.upload_single_attachment = lambda path, t, w, **kw: uploaded.append(t)
    ok = u.upload_patient_files("70001", r"C:\scan\12092026_002.pdf", r"C:\scan\12092026_003.pdf",
                                r"C:\scan\12092026_004.pdf", date_of_service="11/18/2026")
    return ok, uploaded, u.logs

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

r, up, lg = run([])
check("empty case: all three uploaded", r and up == ["Facesheet + receipt", "ID + Insurance Cards", "Medical Record"])

r, up, lg = run(["12092026_002 Facesheet + receipt N/A", "12092026_003 ID + Insurance Cards N/A"])
check("two already attached: only Medical Record uploaded", r and up == ["Medical Record"])
check("log says why it was skipped", any("already attached" in l for l in lg))

r, up, _ = run(["12092026_002 Medical Record N/A"])
check("same file name but a different type: still uploaded", "Facesheet + receipt" in up)

r, up, _ = run(["12092026_0021 Facesheet + receipt N/A", "112092026_002 Facesheet + receipt"])
check("a longer, different file name does not count as a match", "Facesheet + receipt" in up)

r, up, _ = run(["AUTH Authorization", "Scan2026-10-14 Labs & Pre-Op"])
check("unrelated attachments: all three uploaded", len(up) == 3)
print("\nALL PASS" if ok else "\nSOME FAILED")
