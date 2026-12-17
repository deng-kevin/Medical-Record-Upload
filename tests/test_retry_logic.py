"""Fake-browser checks for the retry fixes. Run: python test_retry_logic.py <path to medical_records_uploader.py>"""
import os, importlib.util, sys, types
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")

spec = importlib.util.spec_from_file_location("uploader", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

def set_everywhere(name, value):
    """Replace a module-level name in the program and in every part of the uploader package."""
    for mm in [mod] + [v for k, v in sorted(sys.modules.items()) if k.startswith("uploader.")]:
        if hasattr(mm, name):
            setattr(mm, name, value)
U = mod.MedicalRecordsUploader


class El:
    text = ""
    def click(self): pass
    def send_keys(self, *a): pass
    def is_displayed(self): return True
    def is_enabled(self): return True
    def get_attribute(self, name): return "panel-collapse collapse in"
    def find_element(self, *a): return El()
    def find_elements(self, *a): return []


class Driver:
    def find_element(self, *a): return El()
    def find_elements(self, *a): return [El()]
    def execute_script(self, *a): return None


class Var:
    def __init__(self, v): self.v = v
    def get(self): return self.v


def make():
    u = U.__new__(U)
    u.driver = Driver()
    u.logs = []
    u.log = lambda m: u.logs.append(m)
    u._uploaded_parts, u._path_uploaded = {}, {}
    u.report_date_cache, u._no_date_picks = {}, {}
    u.auto_close_case = Var(False)
    u._dismiss_blockers = lambda: None
    u._dismiss_attachment_modal = lambda: None
    u._find_search_box = lambda wait: El()
    u._click_search_result = lambda wait, s, dob=None: True
    u._chart_conflicts_with_mrn = lambda mrn: False
    u._find_panel_by_date = lambda d, closest_fallback=False: El()
    u._note_failure = lambda step: None
    u._scroll_into_panel = lambda el: None
    mod.time.sleep = lambda s: None
    return u

ok = True
def check(name, cond):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name)

# ---- Records: medical record fails on attempt 1, retry same MRN ----
u = make()
calls, fail_once = [], {"Medical Record"}
def fake_upload(path, t, wait, **kw):
    calls.append(t)
    if t in fail_once:
        fail_once.discard(t)
        raise Exception("simulated failure")
u.upload_single_attachment = fake_upload
r1 = u.upload_patient_files("70003", "demo.pdf", "ins.pdf", "rec.pdf", date_of_service="05/15/2026")
first = list(calls); calls.clear()
r2 = u.upload_patient_files("70003", "demo.pdf", "ins.pdf", "rec.pdf", date_of_service="05/15/2026")
check("records attempt 1 fails", r1 is False)
check("records attempt 1 tried all three", first == ["Facesheet + receipt", "ID + Insurance Cards", "Medical Record"])
check("records retry uploads ONLY the missing Medical Record", calls == ["Medical Record"])
calls.clear(); u.logs.clear()
r3 = u.upload_patient_files("70003", "demo.pdf", "ins.pdf", "rec.pdf", date_of_service="05/15/2026")
check("all three already on this case: nothing uploaded, department not un-signed",
      calls == [] and any("not un-signing the department" in l for l in u.logs)
      and not any("Checking for 'Un-Sign Department'" in l for l in u.logs))
check("records retry succeeds", r2 is True)

# ---- Records: Done clicked, SIS slow to list it: the retry doesn't upload it twice ----
us = make()
listed = {"rows": ["Signed Op Note op_note"]}
us._attachment_rows_text = lambda *a, **k: list(listed["rows"])
sent = []
fails = {'n': 1}
def slow_list(path, t, wait, before=None):
    sent.append((t, len(before or [])))
    if t == "Medical Record" and fails["n"]:
        fails["n"] -= 1
        us._unconfirmed_upload = (path, t, len(before or []))
        raise Exception("rec.pdf did not appear in the attachment list")
us.upload_single_attachment = slow_list
r1 = us.upload_patient_files("70004", "demo.pdf", "ins.pdf", "rec.pdf", date_of_service="05/15/2026")
listed["rows"].append("Medical Record scan_xyz")          # it showed up after all
sent.clear()
r2 = us.upload_patient_files("70004", "demo.pdf", "ins.pdf", "rec.pdf", date_of_service="05/15/2026")
check("slow to list: attempt 1 fails, the retry sees it now and uploads nothing",
      r1 is False and r2 is True and sent == [] and any("shows up now" in l for l in us.logs))
us = make(); fails['n'] = 1; listed["rows"] = ["Signed Op Note op_note"]; sent.clear()
us._attachment_rows_text = lambda *a, **k: list(listed["rows"])
us.upload_single_attachment = slow_list
us.upload_patient_files("70005", "demo.pdf", "ins.pdf", "rec.pdf", date_of_service="05/15/2026")
sent.clear()
r3 = us.upload_patient_files("70005", "demo.pdf", "ins.pdf", "rec.pdf", date_of_service="05/15/2026")
check("…when it still isn't listed, the retry uploads it again", r3 is True and sent == [("Medical Record", 0)])

# ---- Reviewed buttons: hidden ones don't count; two rows naming the file ----
class B:
    def __init__(s, shown=True, row=""): s.shown, s.row = shown, row
    def is_displayed(s): return s.shown
class RevPage:
    def __init__(s, buttons): s.buttons, s.clicked = buttons, None
    def find_elements(s, by, sel): return s.buttons
    def execute_script(s, js, *a):
        if "closest" in js: return a[0].row
        if "triggerHandler" in js: s.clicked = a[0]
v = make(); v._scroll_specimen_lists = lambda: None; v._scroll_into_panel = lambda el: None
older = B(row="report_older 11/01")
v.driver = RevPage([B(shown=False), older])
check("a hidden Reviewed button isn't counted", v._reviewed_button_count() == 1)
same1, same2, other = B(row="SPEC_A_2025 first"), B(row="SPEC_A_2025 again"), B(row="unrelated")
v.driver = RevPage([same1, same2, other])
check("two rows name the file: the last of those is clicked, never another report's",
      v._click_reviewed_for_file("C:/x/SPEC_A_2025.pdf", allow_last_guess=False) and v.driver.clicked is same2)

# ---- Records: retry with a DIFFERENT MRN uploads everything ----
calls.clear(); fail_once.add("Medical Record")
u._uploaded_parts = {}
u.upload_patient_files("11111", "demo.pdf", "ins.pdf", "rec.pdf", date_of_service="05/15/2026")
calls.clear()
u.upload_patient_files("22222", "demo.pdf", "ins.pdf", "rec.pdf", date_of_service="05/15/2026")
check("records retry with new MRN uploads all three", len(calls) == 3)
check("records new-MRN warning names the old MRN", any("MRN 11111" in m for m in u.logs))

# ---- Pathology: Reviewed fails after upload, retry only clicks Reviewed ----
u = make()
set_everywhere("WebDriverWait", lambda d, t, **kw: types.SimpleNamespace(until=lambda cond: El()))
uploads = []
real_send = El.send_keys
El.send_keys = lambda self, *a: uploads.append(a) if a and str(a[0]).endswith(".pdf") else None
results = iter([False, True])   # Reviewed: fails first, works on retry
modes = []
# The page: one more Reviewed button for each report sent (none before).
u._reviewed_button_count = lambda: len(uploads)
u._scroll_specimen_lists = lambda: None
def fake_reviewed(fp, allow_last_guess=True, need_name=False):
    modes.append(allow_last_guess)
    res = next(results)
    u._reviewed_miss = None if res else "none"
    return res
u._click_reviewed_for_file = fake_reviewed
w = mod.WebDriverWait(None, 15)
p1 = u.process_path_patient("C:/x/path1.pdf", "Doe, Jane 01/01/1970", w, date_collected="05/15/2026")
hint_after_first = u._last_failure_hint
n_after_first = len(uploads)
p2 = u.process_path_patient("C:/x/path1.pdf", "Doe, Jane 01/01/1970", w, date_collected="05/15/2026")
check("pathology attempt 1 fails at Reviewed", p1 is False)
check("pathology attempt 1 uploaded once", n_after_first == 1)
check("pathology retry did NOT upload again", len(uploads) == 1)
check("pathology retry used strict Reviewed (no last-button guess)", modes == [True, False])
check("pathology retry succeeds", p2 is True)
check("failure hint explains Retry = Reviewed only", "Reviewed only" in hint_after_first)

# ---- Pathology: ambiguous on retry -> no upload, no guess ----
uploads.clear()
u._path_uploaded = {"C:/x/path2.pdf": {"search": "Roe, Ann 02/02/1980"}}
def amb(fp, allow_last_guess=True, need_name=False):
    u._reviewed_miss = "ambiguous"; return False
u._click_reviewed_for_file = amb
p3 = u.process_path_patient("C:/x/path2.pdf", "Roe, Ann 02/02/1980", w)
check("ambiguous retry fails without uploading", p3 is False and not uploads)
check("ambiguous retry hint says mark by hand + Skip", "click Skip" in u._last_failure_hint)

# ---- Pathology: no Reviewed button at all on retry -> upload again ----
uploads.clear()
u._path_uploaded = {"C:/x/path3.pdf": {"search": "Poe, Ed 03/03/1990"}}
seq = iter([False, True])
def none_then_ok(fp, allow_last_guess=True, need_name=False):
    r = next(seq); u._reviewed_miss = None if r else "none"; return r
u._click_reviewed_for_file = none_then_ok
p4 = u.process_path_patient("C:/x/path3.pdf", "Poe, Ed 03/03/1990", w)
check("earlier upload never landed -> uploads again and succeeds", p4 is True and len(uploads) == 1)

# ---- Pathology: no new Reviewed button after Done (an older report has one) ----
# Step 7 must not click the older report's button; the retry counts again.
uploads.clear()
u._path_uploaded = {}
older = 1                                    # an older unreviewed report is in the chart
landed = {"v": False}                        # the new report never shows up
u._reviewed_button_count = lambda: older + (1 if landed["v"] else 0)
asked = []
def strict(fp, allow_last_guess=True, need_name=False):
    asked.append((allow_last_guess, need_name)); u._reviewed_miss = "ambiguous"; return False
u._click_reviewed_for_file = strict
p5 = u.process_path_patient("C:/x/path5.pdf", "Hoe, Al 05/05/1950", w)
check("no new button after Done: Reviewed only for a row naming the file (no guess)",
      p5 is False and asked == [(False, True)] and "older report" in u._last_failure_hint)
check("…remembered as not seen", u._path_uploaded["C:/x/path5.pdf"]["seen"] is False)
p6 = u.process_path_patient("C:/x/path5.pdf", "Hoe, Al 05/05/1950", w)
check("retry, still no new button: the report is uploaded again", len(uploads) == 2
      and any("never showed up in the chart" in l for l in u.logs))
uploads.clear(); u.logs.clear(); asked.clear()
u._path_uploaded = {"C:/x/path6.pdf": {"search": "Hoe, Al 05/05/1950", "seen": False, "before": 1}}
landed["v"] = True                           # it showed up after all
def ok_named(fp, allow_last_guess=True, need_name=False):
    asked.append((allow_last_guess, need_name)); return True
u._click_reviewed_for_file = ok_named
p7 = u.process_path_patient("C:/x/path6.pdf", "Hoe, Al 05/05/1950", w)
check("retry, the new button is there now: Reviewed only, no second upload",
      p7 is True and not uploads and asked == [(False, False)])

# ---- _click_reviewed_for_file: the only button on the page, row not naming the file ----
v = make(); v._scroll_specimen_lists = lambda: None; v._row_names_file = lambda row, fp: False
check("need_name: the only button (an older report's) is not clicked",
      v._click_reviewed_for_file("C:/x/new.pdf", allow_last_guess=False, need_name=True) is False
      and v._reviewed_miss == "ambiguous")
check("without need_name the only button is still used (the normal case)",
      v._click_reviewed_for_file("C:/x/new.pdf") is True)

El.send_keys = real_send
print("\nALL PASS" if ok else "\nSOME FAILED")
