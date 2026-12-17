"""Fake-page checks for the faster close-case waits. Args: <uploader.py>"""
import os, importlib.util, sys, time
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
from selenium.common.exceptions import NoSuchElementException

class El:
    def __init__(self, page, key, text=""):
        self.page, self.key, self._text = page, key, text
    @property
    def text(self): return self.page.case_text() if self.key == "case" else self._text
    def is_displayed(self): return True
    def is_enabled(self): return True
    def click(self): self.page.click(self.key)
    def find_elements(self, by, val):
        return [El(self.page, "icon")] if val == "cdetails_unsign_icon" else []
    def get_attribute(self, n): return ""

class Page:
    """scenario: 'ok' | 'override' | 'cannot' | 'cannot_late' | 'nosignedtext'
    ('cannot_late': SIS's error box shows first, its message 0.5 s later)"""
    def __init__(self, scenario):
        self.s, self.t_yes, self.signed_at = scenario, None, None
        self.t_icon = None
    def now(self): return time.time()
    def present(self, key):
        n = self.now()
        if key == "home": return True
        if key == "yes": return self.t_icon is not None and n > self.t_icon + 0.4 and not self.s.startswith("cannot") and self.t_yes is None
        if key == "cannot": return self.s.startswith("cannot") and self.t_icon is not None and n > self.t_icon + 0.3
        if key == "override": return self.s == "override" and self.t_yes is not None and n > self.t_yes + 0.8
        return False
    def case_text(self):
        if self.s == "ok" and self.t_yes is not None and self.now() > self.t_yes + 0.7:
            return "Case Signed  Pelvic exam  11/18/2026"
        return "Case Not Signed  Pelvic exam  11/18/2026"
    def click(self, key):
        if key == "yes": self.t_yes = self.now()
    KEYS = {"facesheet-home-button": "home", "unsign_yes_btn": "yes",
            "[data-test-id='error_notification_message']": "cannot",
            "[data-test-id='sign-modal-override-btn']": "override", "[ng-click='ErrorNotificationCtrl.okClicked()']": "cannot"}
    def find_elements(self, by, val):
        k = self.KEYS.get(val)
        return [El(self, k, "Another user is editing")] if k and self.present(k) else []
    def find_element(self, by, val):
        r = self.find_elements(by, val)
        if not r: raise NoSuchElementException(val)
        return r[0]
    def execute_script(self, js, *a):
        if "error_notification_message" in js:       # the message text, as SIS fills it in
            if not self.present("cannot"): return ""
            if self.s == "cannot_late":
                return "Specimen Results must be completed" if self.now() > self.t_icon + 0.8 else ""
            return "Another user is editing"
        if "closest" in js: return El(self, "case")
        if "'summary'" in js: return "home"          # where the chart is: a page with the home button
        if "triggerHandler" in js and a and getattr(a[0], "key", "") == "icon": self.t_icon = self.now()
        if "triggerHandler" in js and a and getattr(a[0], "key", "") == "override": self.t_yes = None
        return None

def run(scenario):
    u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
    u.logs = []; u.log = u.logs.append
    u.driver = Page(scenario)
    u._check_all_phase_times = lambda root=None: False
    u._find_panel_by_date = lambda d, closest_fallback=False: El(u.driver, "panel")
    u._sign_modal_text = lambda: "Missing items"
    u._click_sign_popup_ok = lambda: None
    u._click_sign_confirmation_no = lambda: None
    m.time.sleep = lambda s: None if s >= 1.5 and False else orig_sleep(s)
    t = time.time()
    res = u.sign_department(None, "00000", target_date="11/18/2026")
    return res, time.time() - t, u.logs

orig_sleep = time.sleep
ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

r, secs, logs = run("ok")
print(f"  normal sign took {secs:.1f}s (home pause 1.5s included)")
check("normal sign -> True", r is True)
check("normal sign confirmed by 'Case Signed' on page", any("Case Signed" in l for l in logs))
check("normal sign is fast (< 4s, was ~11s)", secs < 4)

r, secs, logs = run("override")
check("validation error -> not signed (phase times incomplete)", r is False and any("validation" in l.lower() or "Sign popup" in l for l in logs))

r, secs, logs = run("cannot")
check("'another user editing' -> False, caught right away", r is False and any("blocked" in l for l in logs) and secs < 3.5)

u_late = None
def run_keep(scenario):
    global u_late
    u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
    u.logs = []; u.log = u.logs.append
    u.driver = Page(scenario)
    u._check_all_phase_times = lambda root=None: False
    u._find_panel_by_date = lambda d, closest_fallback=False: El(u.driver, "panel")
    u_late = u
    return u.sign_department(None, "00000", target_date="11/18/2026"), u.logs
r, logs = run_keep("cannot_late")
check("SIS's message filled in after its box shows: the program waits and reads it",
      r is False and any("Sign blocked by SIS: Specimen Results must be completed" in l for l in logs)
      and u_late._last_close_note == "Specimen Results not completed")

r, secs, logs = run("nosignedtext")
print(f"  no 'Case Signed' text: took {secs:.1f}s")
check("page never says 'Case Signed' -> old rule (no error = closed)", r is True)
check("...and no slower than before (~1.5 + 0.4 + 5.5 + margin)", secs < 9)

# The case can't be found again when closing: never the first sign icon on the page.
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
u.logs = []; u.log = u.logs.append
u.driver = Page("normal")
u._find_panel_by_date = lambda d, closest_fallback=False: None
r = u.sign_department(None, "00000", target_date="11/18/2026")
check("dated case not found again: not closed, no sign icon clicked",
      r is False and u.driver.t_icon is None and any("could not be found again" in l for l in u.logs))

# A wait that runs out says which kind of failure, without Selenium's empty "Message:".
from selenium.common.exceptions import TimeoutException as _TO
for exc, want_detail in ((_TO(), None), (_TO("Message: \n  (Session info: chrome=1)"), None),
                         (_TO("waiting for the Yes button"), "waiting for the Yes button")):
    u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
    u.logs = []; u.log = u.logs.append
    u.driver = Page("normal")
    def boom(d, closest_fallback=False, exc=exc):
        raise exc
    u._find_panel_by_date = boom
    r = u.sign_department(None, "00000", target_date="11/18/2026")
    line = next((l for l in u.logs if "timed out" in l), "")
    check(f"timeout {str(exc)[:30]!r}: one clean line"
          + (f" with its detail" if want_detail else ", no empty 'Message:'"),
          r is False and line and "Message" not in line and "Session info" not in line
          and ((want_detail in line) if want_detail else "Detail" not in line))

# A case that already reads "Case Signed" is left alone: the icon would toggle it open.
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
u.logs = []; u.log = u.logs.append
u.driver = Page("normal")
u._find_panel_by_date = lambda d, closest_fallback=False: El(u.driver, "panel")
u._case_shows_signed = lambda root, date: True
r = u.sign_department(None, "00000", target_date="11/18/2026")
check("case already signed: counted as closed, sign icon never clicked",
      r is True and u.driver.t_icon is None and any("already reads 'Case Signed'" in l for l in u.logs))

# Override is decided by this case's own phase times, not another case's on the page.
class Cell:
    def __init__(self, filled, shown=True): self.filled, self.shown = filled, shown
    def get_attribute(self, name):
        if name == "textContent": return "08:00" if self.filled else ""
        return "time-data" if self.filled else "time-data not-started"
    @property
    def text(self): return "08:00" if self.filled and self.shown else ""   # Selenium: visible text only
class Box:
    def __init__(self, cells): self.cells = cells
    def find_elements(self, by, sel): return self.cells
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
u.driver = Box([Cell(True)] * 6)                       # another case on the page: all filled
check("this case's times incomplete, another case's complete: no Override",
      u._check_all_phase_times(Box([Cell(True)] * 3 + [Cell(False)] * 3)) is False)
check("this case's times complete: Override allowed", u._check_all_phase_times(Box([Cell(True)] * 6)) is True)
check("times all filled but the panel still opening (not on screen): still complete",
      u._check_all_phase_times(Box([Cell(True, shown=False)] * 6)) is True)
check("this case shows no time cells: the page decides (as before)", u._check_all_phase_times(Box([])) is True)
check("this case shows only 3 cells, all filled: not complete (the page doesn't fill in the rest)",
      u._check_all_phase_times(Box([Cell(True)] * 3)) is False)

# Two signed op notes; the second one's tab never loads: "can't tell", never "blank".
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
u.logs = []; u.log = u.logs.append
class OpPage:
    def execute_script(s, js, *a):
        return {"link": object(), "linkShown": True} if "return" in js or a == () else None
    def find_elements(s, by, sel): return ["tab0", "tab1"]
u.driver = OpPage()
u._PHYSICIAN_OP_NOTES_LINK_JS = "return links"
reads = iter([{"count": 2, "signed": 2, "signedIdx": [0, 1], "selIdx": 0, "selSigned": True,
               "words": 3, "textLoaded": True}, None])
u._read_op_notes = lambda limit=8.0, want_idx=None: next(reads)
got = u._physician_op_note_signed()
check("a second signed op note whose tab never loads: can't tell (None), not 'blank'",
      got is None and any("didn't load" in l for l in u.logs))

# No case date (F6 on a page whose DOS can't be read): nothing is clicked.
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
u.logs = []; u.log = u.logs.append
class NoTouch:
    def __getattr__(s, name): raise AssertionError("the page was used: " + name)
u.driver = NoTouch()
check("closing without the case's date: refused, the page isn't touched",
      u.sign_department(None, "00000", target_date=None) is False
      and any("date is not known" in l for l in u.logs))
check("…nor with a placeholder such as '--' or 'N/A' in the date's place",
      u.sign_department(None, "00000", target_date="--") is False
      and u.sign_department(None, "00000", target_date="N/A") is False)

# The sign pop-up's text, without its own buttons' labels run into the end.
class _TextDriver:
    def __init__(s, t): s.t = t
    def execute_script(s, *a): return s.t
for raw, want in [
        ("The following departments need to be signed, before the case can be signed: "
         "Order Signature OverrideOK", "…can be signed: Order Signature"),
        ("Mandatory fields missing: Pre-Admit Call\nOverride\nOK", "…missing: Pre-Admit Call"),
        ("Specimen Results must be signed", "Specimen Results must be signed")]:
    u.driver = _TextDriver(raw)
    got = u._sign_modal_text()
    check(f"sign pop-up text without its button labels: {want!r}", got.endswith(want.lstrip("…")))
print("\nALL PASS" if ok else "\nSOME FAILED")
