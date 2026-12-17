"""Check Files phase 3: every patient is looked up in SIS before the run."""
import re, os, sys, queue, types, importlib.util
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
m.time.sleep = lambda s: None

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

class Box:
    def __init__(s, page): s.page = page
    def click(s): pass
    def send_keys(s, k):
        if k in (m.Keys.CONTROL + 'a', m.Keys.DELETE): s.page.typed = ""
        else: s.page.typed += k
class Page:
    """chart: search text -> list of case dates on that patient's chart."""
    def __init__(s, charts): s.charts, s.typed, s.opened = charts, "", None
def make(mode, charts, answers=()):
    u = U.__new__(U)
    u.logs = []; u.log = u.logs.append
    u.driver = Page(charts)
    u.batch_folder = u._check_folder = r"C:\scan"
    u.mrn_cache, u.dos_cache, u.date_collected_cache, u.report_date_cache = {}, {}, {}, {}
    u._processed_files, u._check_stop, u._no_date_picks = set(), False, {}
    u._mrn_request_q, u._mrn_response_q = queue.Queue(), queue.Queue()
    u.asked = []
    class Q:
        def put(q, item):
            u.asked.append(item)
            u._mrn_response_q.put(answers[len(u.asked) - 1] if len(u.asked) <= len(answers) else None)
    u._mrn_request_q = Q()
    u._dismiss_blockers = lambda: None
    u._find_search_box = lambda w: Box(u.driver)
    u._sis_ready = lambda: True
    u._browser_alive = lambda: True
    u._signed_out = lambda: False
    u._ui = lambda *a, **k: None
    u.check_status_label = types.SimpleNamespace(config=lambda **k: None)
    def click_result(w, text, dob=None):
        if text in u.driver.charts:
            u.driver.opened = text; return True
        u._last_failure_hint = "The search dropdown opened but had no visible patient."
        return False
    u._click_search_result = click_result
    u._path_search_by_last_name = lambda w, s: False
    u._chart_conflicts_with_mrn = lambda mrn: False
    u._find_panel_by_date = lambda d, closest_fallback=False: (
        object() if d in u.driver.charts.get(u.driver.opened, []) else None)
    u._log_open_panel_dates = lambda: list(u.driver.charts.get(u.driver.opened, []))
    u._most_recent_case_panel = lambda: ((object(), "x") if u.driver.charts.get(u.driver.opened) else (None, None))
    u._pick_case_without_date = lambda fp: object() if u.driver.charts.get(u.driver.opened) else None
    set_everywhere("WebDriverWait", lambda d, t, **kw: types.SimpleNamespace(until=lambda c: True))
    return u

def files(u, mode, entries):
    """entries: [(filename, search, date)]"""
    names = []
    for fn, search, date in entries:
        fp = os.path.join(u.batch_folder, fn)
        u.mrn_cache[fp] = search
        (u.dos_cache if mode == "Records" else u.date_collected_cache)[fp] = date
        names.append(fn)
    return names

# 1. All found: no questions
u = make("Records", {"70001": ["12/01/2026"], "70002": ["12/02/2026"]})
names = files(u, "Records", [("a_001.pdf", "70001", "12/01/2026"), ("a_004.pdf", "70002", "12/02/2026")])
note = u._check_patients_in_sis("Records", names, [])
check("all patients and cases found -> no questions", not u.asked and "2/2" in note)

# 2. Wrong MRN: asked once, corrected MRN checked again and kept
u = make("Records", {"70001": ["12/01/2026"]}, answers=["70001"])
names = files(u, "Records", [("a_001.pdf", "70010", "12/01/2026")])
note = u._check_patients_in_sis("Records", names, [])
fp = os.path.join(u.batch_folder, "a_001.pdf")
check("MRN not in SIS -> asked during Check Files", len(u.asked) == 1 and "found no patient" in u.asked[0][2])
check("corrected MRN is checked again and used by the run", u.mrn_cache[fp] == "70001" and "1/1" in note)
st = [t for _, t in u._ocr_stories[fp]["steps"]]
check("OCR debug history: SIS problem, then what you typed and that it worked",
      any("found no patient" in t for t in st) and any("you typed '70001' -> patient and case found" in t for t in st)
      and u._ocr_stories[fp]["current"] == "70001")

# 3. Patient found but no case on that date; Skip leaves it out of the run
skipped = []
u = make("Records", {"70001": ["11/20/2026"]}, answers=[None])
names = files(u, "Records", [("a_001.pdf", "70001", "12/01/2026")])
note = u._check_patients_in_sis("Records", names, skipped)
check("no case on the date -> asked, with the chart's case dates",
      u.asked and "No case dated 12/01/2026" in u.asked[0][2] and "11/20/2026" in u.asked[0][2])
check("Skip -> left out of the run, listed as skipped, not marked done",
      fp in u._check_left_out and skipped == ["a_001.pdf"] and fp not in u._processed_files and "left out" in note)
check("OCR debug history: Skip -> 'left out', correct answer unknown",
      u._ocr_stories[fp]["outcome"] == "left out" and u._story_verdict(fp, u._ocr_stories[fp])[2])

# 4. Same text again after fixing SIS (case added) -> passes
u = make("Records", {"70001": ["11/20/2026"]}, answers=["70001"])
names = files(u, "Records", [("a_001.pdf", "70001", "12/01/2026")])
orig = u._click_search_result
def add_case_then_click(w, t, dob=None):
    if u.asked: u.driver.charts["70001"].append("12/01/2026")
    return orig(w, t)
u._click_search_result = add_case_then_click
note = u._check_patients_in_sis("Records", names, [])
check("case added in SIS, OK with the same text -> checked again and passes", len(u.asked) == 1 and "1/1" in note)
check("OCR debug history: OK with the same text is recorded as such",
      any("same text" in t and "found" in t for _, t in u._ocr_stories[os.path.join(u.batch_folder, "a_001.pdf")]["steps"]))

# 5. Pathology: fallback found the patient -> the run searches the SIS spelling
u = make("Pathology", {})
names = files(u, "Pathology", [("p_008.pdf", "Vance, Halg 06/06/1950", "12/08/2026")])
def fallback(w, s):
    u._fallback_row_text = "VANCE, HAL G 70003 Male, 06/06/1950 (76 yrs)"
    u.driver.opened = "x"; u.driver.charts["x"] = ["12/08/2026"]; return True
u._path_search_by_last_name = fallback
note = u._check_patients_in_sis("Pathology", names, [])
fp = os.path.join(u.batch_folder, "p_008.pdf")
check("name fallback found the patient -> run will search 'Vance, Hal G 06/06/1950'",
      u.mrn_cache[fp] == "Vance, Hal G 06/06/1950" and not u.asked)
check("OCR debug history: SIS's spelling recorded and used",
      u._ocr_stories[fp]["current"] == "Vance, Hal G 06/06/1950"
      and any("listed in SIS as 'Vance, Hal G 06/06/1950'" in t for _, t in u._ocr_stories[fp]["steps"]))

# 6. Pathology without a date: chart with cases passes (case worked out, never asked)
u = make("Pathology", {"Ross, Ida 01/01/1960": ["12/01/2026"]})
names = files(u, "Pathology", [("p_001.pdf", "Ross, Ida 01/01/1960", None)])
u._check_patients_in_sis("Pathology", names, [])
check("no collected date -> case worked out, no question", not u.asked)

# 7. SIS not open -> skipped with a note, nothing asked
u = make("Records", {}); u._sis_ready = lambda: False
names = files(u, "Records", [("a_001.pdf", "70001", "12/01/2026")])
note = u._check_patients_in_sis("Records", names, [])
check("SIS not open -> check skipped with a note", "not open" in note and not u.asked)

# 8. Already processed files are not looked up
u = make("Records", {})
names = files(u, "Records", [("a_001.pdf", "70001", "12/01/2026")])
u._processed_files.add(os.path.join(u.batch_folder, "a_001.pdf"))
check("already processed -> not looked up", u._check_patients_in_sis("Records", names, []) == "" and not u.asked)

# 9. Stop pressed during the check
u = make("Records", {"70001": ["12/01/2026"]}); u._check_stop = True
u._set_checking_state = lambda a: None
names = files(u, "Records", [("a_001.pdf", "70001", "12/01/2026")])
check("Stop during the SIS check -> stops", u._check_patients_in_sis("Records", names, []) == "__STOP__")

# 10. A lookup that crashes is not asked about; the run tries it as usual
u = make("Records", {"70001": ["12/01/2026"]})
names = files(u, "Records", [("a_001.pdf", "70001", "12/01/2026")])
def boom(w): raise m.TimeoutException("search box not ready")
u._find_search_box = boom
note = u._check_patients_in_sis("Records", names, [])
check("lookup error -> not asked, counted as not checked", not u.asked and "could not be checked" in note)

# 10b. Not found on the first look (SIS slow), found on the automatic recheck: never asked
u = make("Records", {"70001": ["12/01/2026"], "70002": ["12/02/2026"]})
names = files(u, "Records", [("a_001.pdf", "70001", "12/01/2026"), ("a_004.pdf", "70002", "12/02/2026")])
real_click, calls = u._click_search_result, []
def slow_first(w, text, dob=None):
    calls.append(text)
    if text == "70002" and calls.count("70002") == 1:      # first look: dropdown still empty
        u._last_failure_hint = "The search dropdown opened but had no visible patient."
        return False
    return real_click(w, text)
u._click_search_result = slow_first
note = u._check_patients_in_sis("Records", names, [])
log = "\n".join(u.logs)
check("not found at first, found on the automatic recheck -> nothing asked, 2/2",
      not u.asked and "2/2" in note and "AUTOMATIC RECHECK: 1 patient(s)" in log
      and "Found on the second look" in log and calls.count("70002") == 2 and calls.count("70001") == 1)

# 10c. Wrong in SIS on both looks: asked once, only after the recheck
u = make("Records", {"70001": ["12/01/2026"]})
names = files(u, "Records", [("a_001.pdf", "70010", "12/01/2026")])
note = u._check_patients_in_sis("Records", names, [])
log = "\n".join(u.logs)
check("fails twice -> asked once, after the automatic recheck",
      len(u.asked) == 1 and log.index("AUTOMATIC RECHECK") < log.index("Asking about")
      and "Still: SIS found no patient" in log)

# 10d. A lookup error, then the recheck works: counted as found, nothing asked
u = make("Records", {"70001": ["12/01/2026"]})
names = files(u, "Records", [("a_001.pdf", "70001", "12/01/2026")])
box_calls = []
def flaky_box(w):
    box_calls.append(1)
    if len(box_calls) == 1:
        raise m.TimeoutException("search box not ready")
    return Box(u.driver)
u._find_search_box = flaky_box
note = u._check_patients_in_sis("Records", names, [])
check("lookup error, then the recheck works -> 1/1, nothing asked",
      not u.asked and "1/1" in note and "could not be checked" not in note)

# 11. Row text -> search text
check("SIS row -> 'Last, First M DOB'",
      U._search_from_row("O'NEIL, MARY ANN 12345 Female, 02/03/1944 (82 yrs)") == "O'Neil, Mary Ann 02/03/1944")

# 12. Whole Check Files flow (Records): OCR -> SIS check -> summary
import tempfile
d = tempfile.mkdtemp(prefix="sischeck_")
for n in ["s_001.pdf", "s_002.pdf", "s_003.pdf", "s_004.pdf", "s_005.pdf", "s_006.pdf"]:
    open(os.path.join(d, n), "wb").close()
u = make("Records", {"70001": ["12/01/2026"]}, answers=[None])
u.batch_folder = u._check_folder = d
u.mode = types.SimpleNamespace(get=lambda: "Records")
u.test_mode = types.SimpleNamespace(get=lambda: False)
mrns = {"s_001.pdf": "70001", "s_004.pdf": "70999"}
u.extract_mrn_from_pdf = lambda fp: mrns[os.path.basename(fp)]
u._extract_date_of_service = lambda: "12/01/2026"
u._record_ocr_debug = lambda *a: None
u._write_ocr_debug = lambda: None
u._last_ocr_text_raw = ""
u._dialog_polling_active = True
states = []
u._set_checking_state = states.append
u._ui = lambda f, *a, **k: f(*a, **k)
shown = []
u.check_status_label = types.SimpleNamespace(config=lambda **kw: shown.append(kw.get("text")))
u._do_check_files()
log = "\n".join(u.logs)
check("full Check Files: SIS phase ran after OCR", "CHECKING 2 PATIENT(S) IN SIS" in log)
check(f"status shows where it is: reading, a question, the SIS check, then the result ({len(shown)} updates)",
      "Reading 1/2" in shown and "Waiting for your answer…" in shown and "Checking in SIS 2/2" in shown
      and shown.index("Reading 1/2") < shown.index("Checking in SIS 1/2") and "Checking in SIS" not in shown[-1])
T = U._time_left
check("time left: none before two files are read, then from the pace so far",
      T(9, 1, 20) == "" and T(5, 2, 20) == " · about 45 s left" and T(10, 2, 20) == " · about 2 min left" and T(60, 2, 20) == " · about 9 min left"
      and T(10, 20, 20) == "" and T(1, 2, 3) == " · about 5 s left")
check("full Check Files: starts with its own banner (mode, folder, time)",
      re.search(r"▌ CHECK FILES  ·  Records  ·  sischeck_\w+  ·  started \d\d:\d\d", log))
check("full Check Files: wrong MRN asked about, skipped, left out",
      len(u.asked) == 1 and os.path.join(d, "s_004.pdf") in u._check_left_out)
check("full Check Files: summary counts 1/2 ready and finishes",
      "Check Files complete: 1/2 MRNs ready" in log and u.check_files_complete and states[-1] is False)

# 12b. Records: no MRN read from a facesheet, but its name and DOB were: the one SIS
#      patient with that name and exact DOB gives the MRN, and nothing is asked.
d = tempfile.mkdtemp(prefix="sischeck_byname_")
for n in ["s_001.pdf", "s_002.pdf", "s_003.pdf"]:
    open(os.path.join(d, n), "wb").close()
u = make("Records", {"70031": ["12/01/2026"]}, answers=[])
u.batch_folder = u._check_folder = d
u.mode = types.SimpleNamespace(get=lambda: "Records")
u.test_mode = types.SimpleNamespace(get=lambda: False)
def no_mrn(fp):
    u._structured_name, u._structured_dob = ("TESTER", "CARLA"), "05/06/1971"
    return None
u.extract_mrn_from_pdf = no_mrn
u._extract_date_of_service = lambda: "12/01/2026"
u._record_ocr_debug = lambda *a: None
u._write_ocr_debug = lambda: None
u._last_ocr_text_raw = ""
u._dialog_polling_active = True
u._set_checking_state = lambda a: None
u._ui = lambda f, *a, **k: f(*a, **k)
u._sis_ready = lambda: True
looked = []
u._records_mrn_by_name = lambda last, first, dob: looked.append((last, first, dob)) or "70031"
u._do_check_files()
log = "\n".join(u.logs)
check("no MRN on the scan: found in SIS by the facesheet's name and DOB, nothing asked",
      looked == [("TESTER", "CARLA", "05/06/1971")] and not u.asked
      and u.mrn_cache.get(os.path.join(d, "s_001.pdf")) == "70031")
check("…the log says so, and the SIS check then confirms it (1/1 ready)",
      "found" not in "" and "SIS has one patient with its name and DOB — MRN 70031" in log
      and "Check Files complete: 1/1 MRNs ready" in log)
check("…and it is not marked as typed by you", os.path.join(d, "s_001.pdf") not in u.__dict__.get("_typed_now", set()))

# 12c. The same, with the SIS check turned off in Settings: no name lookup, you're asked.
d = tempfile.mkdtemp(prefix="sischeck_off_")
for n in ["s_001.pdf", "s_002.pdf", "s_003.pdf"]:
    open(os.path.join(d, n), "wb").close()
u = make("Records", {"70031": ["12/01/2026"]}, answers=[None])
u.batch_folder = u._check_folder = d
u.mode = types.SimpleNamespace(get=lambda: "Records")
u.test_mode = types.SimpleNamespace(get=lambda: False)
u.extract_mrn_from_pdf = no_mrn
u._extract_date_of_service = lambda: "12/01/2026"
u._record_ocr_debug = lambda *a: None
u._write_ocr_debug = lambda: None
u._last_ocr_text_raw = ""
u._dialog_polling_active = True
u._set_checking_state = lambda a: None
u._ui = lambda f, *a, **k: f(*a, **k)
u._sis_ready = lambda: True
u._sis_check_on = False
looked = []
u._records_mrn_by_name = lambda last, first, dob: looked.append(1) or "70031"
u._do_check_files()
check("SIS check off in Settings: no name lookup in SIS, the MRN is asked for", looked == [] and len(u.asked) == 1)

# 12d. Stop during the name lookups: the next one doesn't start.
u = make("Records", {"70031": ["12/01/2026"]}, answers=[None, None])
d = tempfile.mkdtemp(prefix="sischeck_stop_")
for n in ["s_001.pdf", "s_002.pdf", "s_003.pdf", "s_004.pdf", "s_005.pdf", "s_006.pdf"]:
    open(os.path.join(d, n), "wb").close()
u.batch_folder = u._check_folder = d
u.mode = types.SimpleNamespace(get=lambda: "Records")
u.test_mode = types.SimpleNamespace(get=lambda: False)
u.extract_mrn_from_pdf = no_mrn
u._extract_date_of_service = lambda: "12/01/2026"
u._record_ocr_debug = lambda *a: None
u._write_ocr_debug = lambda: None
u._last_ocr_text_raw = ""
u._dialog_polling_active = True
u._set_checking_state = lambda a: None
u._ui = lambda f, *a, **k: f(*a, **k)
u._sis_ready = lambda: True
looked = []
def stop_after_first(last, first, dob):
    looked.append(1); u._check_stop = True; return None
u._records_mrn_by_name = stop_after_first
u._end_check_stopped = lambda: looked.append("stopped")
u._do_check_files()
check(f"Stop during the name lookups: the next one doesn't start ({looked})", looked == [1, "stopped"])

# _sis_ready itself: a blank / Chrome page answers at once, without waiting
import time as _time
class _Box:
    def is_displayed(self): return True
    def is_enabled(self): return True
class _Drv:
    def __init__(s, url): s.url = url
    @property
    def current_url(s):
        if s.url is None: raise RuntimeError("chrome gone")
        return s.url
    def find_element(s, *a): return _Box()
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
for url, want in (("about:blank", False), ("chrome-error://chromewebdata/", False), (None, False),
                  ("https://sis.example.test/home", True)):
    u.driver = _Drv(url)
    t = _time.time(); r = u._sis_ready(); took = _time.time() - t
    check(f"_sis_ready on {url}: {want}, in {took:.2f}s", r is want and took < 0.5)

# Chrome closed or SIS signed out partway through the SIS check: the check stops
# at once (each lookup on a dead page would wait ~30 s for the search box), the
# rest are left for the run, and nobody is asked about them now.
for how in ("closed", "signed out, Cancel", "signed out, signed in again"):
    set_everywhere("WebDriverWait", lambda d, t, **kw: types.SimpleNamespace(until=lambda c: True))
    u = make("Records", {"70001": ["12/01/2026"], "70002": ["12/02/2026"], "70003": ["12/03/2026"],
                         "70004": ["12/04/2026"]})
    names = files(u, "Records", [("a_001.pdf", "70001", "12/01/2026"), ("a_004.pdf", "70009", "12/02/2026"),
                                 ("a_007.pdf", "70003", "12/03/2026"), ("a_010.pdf", "70004", "12/04/2026")])
    state = {"tries": 0, "signed_in": True, "prompts": 0}
    real_one = u._sis_check_one
    def one(mode, fp, search, date, real_one=real_one, state=state, **kw):
        state["tries"] += 1
        if fp.endswith("a_007.pdf") and state["tries"] == 3:
            if how == "closed": state["alive"] = False
            else: state["signed_in"] = False
            raise RuntimeError("no such window")
        return real_one(mode, fp, search, date, **kw)
    u._sis_check_one = one
    state["alive"] = True
    u._browser_alive = lambda state=state: state["alive"]
    u._signed_out = lambda state=state: not state["signed_in"]
    def sign_in(what="run", state=state):
        state["prompts"] += 1
        if how.endswith("again"):
            state["signed_in"] = True; return True
        return False
    u._wait_for_sign_in = sign_in
    u._note_fix = lambda *a, **k: None
    note = u._check_patients_in_sis("Records", names, [])
    if how.endswith("again"):
        check(f"SIS check, {how}: goes on and checks the rest ({state['tries']} lookups)",
              state["prompts"] == 1 and state["tries"] >= 4 and "3/4" in note)
    else:
        check(f"SIS check, {how}: stops at once ({state['tries']} lookups, none after)",
              state["tries"] == 3 and not u.asked and any("not looked up" in l for l in u.logs))
        check(f"…the patient SIS couldn't find and the rest are left for the run ({note})",
              "1/4" in note and "3 could not be checked" in note)
# 13. The name/DOB lookup in the SIS check: never for an MRN you typed.
def byname(typed, charts, answers=()):
    u = make("Records", charts, answers=answers)
    names = files(u, "Records", [("t_001.pdf", "70010", "12/01/2026")])
    fp = os.path.join(u.batch_folder, "t_001.pdf")
    u.facesheet_who = {fp: (("TESTER", "TINA"), "05/06/1971")}
    u.looked = []
    u._mrn_from_facesheet_name = lambda f: u.looked.append(f) or "70031"
    if typed:
        u._typed_now = {fp}
    return u, names, fp
u, names, fp = byname(True, {"70031": ["12/01/2026"]}, answers=[None])
u._check_patients_in_sis("Records", names, [])
check("typed MRN that finds nobody: not swapped for the name match, you're asked",
      not u.looked and len(u.asked) == 1 and u.mrn_cache[fp] == "70010")
u, names, fp = byname(False, {"70031": ["12/01/2026"]})
u._check_patients_in_sis("Records", names, [])
check("…an MRN OCR read is swapped as before", u.looked and u.mrn_cache[fp] == "70031" and not u.asked)
u, names, fp = byname(False, {"70031": ["11/01/2026"]}, answers=[None])
u._check_patients_in_sis("Records", names, [])
check(f"name match found but no case on the date: the question says so ({u.asked[0][2][:150] if u.asked else ''})",
      len(u.asked) == 1 and "SIS has the facesheet's name and DOB as MRN 70031, but" in u.asked[0][2])
u, names, fp = byname(False, {"70031": ["12/01/2026"]}, answers=["70031"])
u._mrn_from_facesheet_name = lambda f: None
u._check_patients_in_sis("Records", names, [])
check("an MRN you type in the Check in SIS box is then treated as typed",
      u.mrn_cache[fp] == "70031" and fp in u._typed_now)
print("\nALL PASS" if ok else "\nSOME FAILED")
