"""The SIS steps end to end, on a made-up stand-in for SIS (tests/sis_mock.html) in
headless Chrome: search by MRN, open the patient, pick the case by date, upload
the three files through the real Add Attachment dialog (a real file input), check
the profile and close the case (with and without Override), skip files already
attached, refuse an ambiguous search, and never click the sign toggle of a case
that is already closed. Made-up patients and empty PDF files only."""
import os, sys, json, time, types, tempfile, urllib.parse, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
from selenium import webdriver
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name, flush=True)

class Var:
    def __init__(s, v): s.v = v
    def get(s): return s.v
    def set(s, v): s.v = v

scans = tempfile.mkdtemp(prefix="mockscans_")
def scan(name):
    p = os.path.join(scans, name)
    open(p, "wb").write(b"%PDF-1.4\n%made-up test file\n")
    return p

def case(date, times=True, error=None, signed=False, rows=None, canceled=False, **more):
    return dict({"date": date, "times": times, "error": error, "signed": signed, "canceled": canceled,
                 "rows": rows if rows is not None else [{"type": "Signed Op Note", "file": "op_note"}]},
                **more)

def load(d, patients):
    url = "file:///" + os.path.join(HERE, "sis_mock.html").replace("\\", "/") + "#" + \
          urllib.parse.quote(json.dumps({"patients": patients, "lag": 200}))
    d.get("about:blank"); d.get(url)

def events(d): return d.execute_script("return window.events")

o = webdriver.ChromeOptions(); o.add_argument("--headless=new"); o.add_argument("--window-size=1400,1000")
d = webdriver.Chrome(options=o)
data = tempfile.mkdtemp(prefix="mockdata_")
def make(auto_close=True):
    u = U.__new__(U)
    u.driver = d; u.logs = []; u.log = u.logs.append
    u._data_dir = data; u._ui = lambda *a, **k: None
    u._uploaded_parts, u._path_uploaded = {}, {}
    u._close_case_failures, u._incomplete_profiles = [], []
    u.auto_close_case = Var(auto_close)
    u._note_failure = lambda step: None
    u.processing = True
    return u
try:
    # 1. A normal patient: two cases; the files go to the 11/18 one, which is then closed.
    load(d, [{"name": "TESTER, ANNA", "mrn": "70001", "dob": "01/02/1980",
              "cases": [case("12/01/2099", rows=[]), case("11/18/2099")]},
             {"name": "OTHER, BEN", "mrn": "70002", "dob": "03/04/1970", "cases": [case("11/18/2099")]}])
    f1, f2, f3 = scan("20991118_001.pdf"), scan("20991118_002.pdf"), scan("20991118_003.pdf")
    u = make()
    t = time.time()
    r = u.upload_patient_files("70001", f1, f2, f3, date_of_service="11/18/2099")
    took = time.time() - t
    ev = events(d)
    check(f"patient uploaded and closed ({took:.1f}s)", r is True)
    check("the three files went to the 11/18 case, each with its type",
          [e for e in ev if e.startswith("upload")] == [
              "upload 11/18/2099 Facesheet + receipt 20991118_001",
              "upload 11/18/2099 ID + Insurance Cards 20991118_002",
              "upload 11/18/2099 Medical Record 20991118_003"])
    check("…nothing went to the other case", not any("12/01/2099" in e and e.startswith("upload") for e in ev))
    check("the 11/18 case was closed (no Override needed)", "signed 11/18/2099" in ev and not any("override" in e for e in ev))
    check("the log shows the search result line", any(l.strip().startswith("Result: TESTER, ANNA 70001") for l in u.logs))
    check("closed case is not on the unclosed list", u._load_unclosed() == [])

    # 2. The same files again: all three already attached, nothing uploaded twice.
    #    The case is already closed, so its sign toggle must not be clicked either.
    u = make()
    before = len([e for e in events(d) if e.startswith("upload")])
    r = u.upload_patient_files("70001", f1, f2, f3, date_of_service="11/18/2099")
    ev = events(d)
    check("same files again: none uploaded a second time",
          len([e for e in ev if e.startswith("upload")]) == before)
    check("…and the closed case's sign toggle was not clicked (it would reopen it)",
          not any(e.startswith("UNSIGN") for e in ev) and r is True)

    # 1b. No printed date of service: the newest case that isn't booked for later.
    load(d, [{"name": "TESTER, NODATE", "mrn": "70061", "dob": "01/02/1980",
              "cases": [case("11/18/2025"), case("01/05/2099", rows=[])]}])
    u = make(auto_close=False)
    r = u.upload_patient_files("70061", scan("nodate_001.pdf"), scan("nodate_002.pdf"),
                               scan("nodate_003.pdf"), date_of_service=None)
    ev = events(d)
    check("no date of service: the files go to the newest past case, not one booked for later",
          r is True and [e.split()[1] for e in ev if e.startswith("upload")] == ["11/18/2025"] * 3
          and any("dated after today left out" in l for l in u.logs))

    # 3. Validation error with every phase time filled: Override is used.
    load(d, [{"name": "TESTER, CARL", "mrn": "70003", "dob": "05/06/1990",
              "cases": [case("11/19/2099", error="Missing items: nursing notes")]}])
    u = make()
    r = u.upload_patient_files("70003", scan("20991119_001.pdf"), scan("20991119_002.pdf"),
                               scan("20991119_003.pdf"), date_of_service="11/19/2099")
    ev = events(d)
    check("validation error, phase times complete: closed with Override",
          r is True and "error 11/19/2099" in ev and "override 11/19/2099" in ev)

    # 3b. The error is about unsigned Specimen Results: never overridden, even with
    #     every phase time filled (and the page's own "Specimen Results" buttons
    #     must not be mistaken for that error: scenario 3 above).
    load(d, [{"name": "TESTER, HAL", "mrn": "70010", "dob": "06/07/1965",
              "cases": [case("11/26/2099", error="Department not signed: Specimen Results")]}])
    u = make()
    r = u.upload_patient_files("70010", scan("20991126_001.pdf"), scan("20991126_002.pdf"),
                               scan("20991126_003.pdf"), date_of_service="11/26/2099")
    ev = events(d)
    check("error names unsigned Specimen Results: not overridden, counted as incomplete",
          "error 11/26/2099" in ev and not any(e.startswith("override") for e in ev)
          and u._incomplete_profiles and "Specimen Results" in u._incomplete_profiles[-1][2])

    # 4. Validation error with phase times missing: never overridden; kept for Close Unclosed Cases.
    load(d, [{"name": "TESTER, DORA", "mrn": "70004", "dob": "07/08/1985",
              "cases": [case("11/20/2099", times=False, error="Missing items: phase times")]}])
    u = make()
    r = u.upload_patient_files("70004", scan("20991120_001.pdf"), scan("20991120_002.pdf"),
                               scan("20991120_003.pdf"), date_of_service="11/20/2099")
    ev = events(d)
    check("validation error, phase times missing: not overridden, case left open",
          "error 11/20/2099" in ev and not any("override" in e for e in ev)
          and not any(e.startswith("signed") for e in ev))
    check("…the files were still uploaded (the upload itself worked)",
          r is True and len([e for e in ev if e.startswith("upload")]) == 3)
    check("…and the case is on the Close Unclosed Cases list",
          [(e["mrn"], e["date"]) for e in u._load_unclosed()] == [("70004", "11/20/2099")])
    why = u._load_unclosed()[0]["reason"]
    check(f"…with the real reason, how many times are empty ({why})",
          why == "phase times not all filled: 6 of 6 empty (SIS validation error)")
    check("…and no automatic close retry (the same answer would come back)",
          not u.__dict__.get("_close_retry"))
    check("…the run results row says why", u._close_why.get(("70004", "20991120_001.pdf")) == why)

    # 4b. One time missing, the table has headings: the empty slot is named.
    load(d, [{"name": "TESTER, DORA", "mrn": "70017", "dob": "07/08/1985",
              "cases": [case("11/20/2099", times=[True, True, True, True, True, False],
                             timeHeads=["Pre Start", "Pre End", "Op Start", "Op End", "Rec Start", "Rec End"],
                             error="Missing items: phase times")]}])
    u = make()
    u.upload_patient_files("70017", scan("20991120_011.pdf"), scan("20991120_012.pdf"),
                           scan("20991120_013.pdf"), date_of_service="11/20/2099")
    why = [e["reason"] for e in u._load_unclosed() if e["mrn"] == "70017"]
    check(f"one slot empty, table has headings: it is named ({why})",
          why == ["phase times not all filled: 1 of 6 empty: Rec End (SIS validation error)"])

    # 4c. The MRN read from the facesheet belongs to another patient in SIS (a
    #     misread digit): the birth dates differ, so that chart is never opened.
    load(d, [{"name": "TESTER, OTHER", "mrn": "70018", "dob": "03/04/1960",
              "cases": [case("11/20/2099")]}])
    u = make()
    face = scan("20991120_021.pdf")
    u.dob_cache = {face: ("70018", "05/06/1990")}
    r = u.upload_patient_files("70018", face, scan("20991120_022.pdf"),
                               scan("20991120_023.pdf"), date_of_service="11/20/2099")
    ev = events(d)
    check("MRN of another patient (birth dates differ): nothing uploaded, chart not opened",
          r is False and not any(e.startswith("upload") for e in ev))
    check("…and the hint says why (born 03/04/1960, facesheet 05/06/1990)",
          "03/04/1960" in u._last_failure_hint and "05/06/1990" in u._last_failure_hint)
    u = make()
    u.dob_cache = {face: ("70018", "03/04/1960")}
    r = u.upload_patient_files("70018", face, scan("20991120_022.pdf"),
                               scan("20991120_023.pdf"), date_of_service="11/20/2099")
    check("same birth date: uploaded as usual", r is True)
    u = make()
    u.dob_cache = {face: ("70019", "05/06/1990")}      # read 70019; 70018 typed by you
    load(d, [{"name": "TESTER, OTHER", "mrn": "70018", "dob": "03/04/1960",
              "cases": [case("11/20/2099")]}])
    r = u.upload_patient_files("70018", face, scan("20991120_022.pdf"),
                               scan("20991120_023.pdf"), date_of_service="11/20/2099")
    check("an MRN you typed (not the one read) isn't held to the facesheet's DOB", r is True)
    u = make()
    u.dob_cache = {face: ("70018", "05/06/1990")}
    problem, better = u._sis_check_one("Records", face, "70018", "11/20/2099")
    check(f"Check Files' SIS check finds it first, so you're asked before any run ({problem!r:.60})",
          problem and "05/06/1990" in problem and "misread" in problem)

    # 4d. Wrong MRN corrected by the facesheet's name and DOB (Check Files' SIS check).
    carla = {"name": "TESTER, CARLA", "mrn": "70041", "dob": "05/06/1971", "cases": [case("11/20/2099")]}
    other = {"name": "TESTER, OTHER", "mrn": "70018", "dob": "03/04/1960", "cases": [case("11/20/2099")]}
    load(d, [carla, other])
    u = make()
    check("SIS search by name and DOB gives the one patient's MRN",
          u._records_mrn_by_name("TESTER", "CARLA", "05/06/1971") == "70041")
    u = make()
    u.facesheet_who = {face: (("TESTER", "CARLA"), "05/06/1971")}
    problem, better = u._sis_check_one("Records", face, "70099", "11/20/2099")
    check(f"MRN that finds nobody: found by name and DOB, checked, used ({problem}, {better})",
          problem is None and better == "70041")
    u = make()
    u.facesheet_who = {face: (("TESTER", "CARLA"), "05/06/1971")}
    u.dob_cache = {face: ("70018", "05/06/1971")}       # the facesheet DOB is Carla's
    problem, better = u._sis_check_one("Records", face, "70018", "11/20/2099")
    check(f"MRN of another patient (DOB differs): replaced by the name + DOB match ({better})",
          problem is None and better == "70041" and u.dob_cache[face] == ("70041", "05/06/1971"))
    u = make()
    u.facesheet_who = {face: (("TESTER", "CARLA"), "05/06/1971")}
    problem, better = u._sis_check_one("Records", face, "70099", "11/20/2099", name_fallback=False)
    check("an MRN you typed is checked as typed: never swapped for a name match",
          problem and better is None)
    twin = dict(carla, mrn="70042")
    load(d, [carla, twin, other])
    u = make()
    u.facesheet_who = {face: (("TESTER", "CARLA"), "05/06/1971")}
    problem, better = u._sis_check_one("Records", face, "70099", "11/20/2099")
    check("two patients with that name and DOB: not guessed, still asked", problem and better is None)
    load(d, [carla])
    u = make()
    u.facesheet_who = {face: (("TESTER", "CARLA"), "05/06/1971")}
    carla_no_case = dict(carla, cases=[case("10/01/2099")])
    load(d, [carla_no_case])
    problem, better = u._sis_check_one("Records", face, "70099", "11/20/2099")
    check("name + DOB patient without a case on the date: not used (still asked)", problem and better is None)

    # 5. No Signed Op Note attached and Physician → Op Notes empty: uploaded, not
    #    closed, listed for Close Unclosed Cases.
    load(d, [{"name": "TESTER, EVA", "mrn": "70005", "dob": "09/10/1975",
              "cases": [case("11/21/2099", rows=[])]}])
    u = make()
    r = u.upload_patient_files("70005", scan("20991121_001.pdf"), scan("20991121_002.pdf"),
                               scan("20991121_003.pdf"), date_of_service="11/21/2099")
    ev = events(d)
    check("no op note attachment: uploaded, case not closed, sign never clicked",
          r is True and not any(e.startswith("sign-click") for e in ev))
    check("…Physician → Op Notes was looked at (the shown list, never SIS's hidden copy)",
          "opnotes 11/21/2099" in ev and "WRONG-copy-click" not in ev)
    check("…listed as 'no signed op note yet'",
          ("70005", "no signed op note yet") in [(e["mrn"], e["reason"]) for e in u._load_unclosed()])

    # 6. Close Unclosed Cases on that patient once the op note is in SIS: it closes.
    d.execute_script("current.cases[0].rows.push({type: 'Signed Op Note', file: 'op'});")
    u = make()
    check("Close Unclosed Cases closes it once a Signed Op Note is attached (opened by MRN, case by date)",
          u._close_one_case("70005", "11/21/2099", check_op_note=True))
    u._forget_unclosed("70005", "11/21/2099")
    check("…and it leaves the list", "70005" not in [e["mrn"] for e in u._load_unclosed()])

    # 6b. The op note is in SIS itself (Physician → Op Notes), signed, and no op note
    #     attachment: the run closes the case. Physician starts collapsed and is opened.
    load(d, [{"name": "TESTER, OLA", "mrn": "70012", "dob": "02/03/1971",
              "cases": [case("11/22/2099", rows=[], opnotes=[{"signed": True}])]}])
    u = make()
    r = u.upload_patient_files("70012", scan("20991122_001.pdf"), scan("20991122_002.pdf"),
                               scan("20991122_003.pdf"), date_of_service="11/22/2099")
    ev = events(d)
    check("signed op note in Physician → Op Notes: the case is closed",
          r is True and "opnotes 11/22/2099" in ev and "signed 11/22/2099" in ev
          and "WRONG-copy-click" not in ev)
    check("…not on the unclosed list, and the log says why it closed",
          "70012" not in [e["mrn"] for e in u._load_unclosed()]
          and any("op note is signed in SIS" in l for l in u.logs))

    # 6c. An op note there that isn't signed: not closed.
    load(d, [{"name": "TESTER, PIA", "mrn": "70013", "dob": "02/03/1972",
              "cases": [case("11/23/2099", rows=[], opnotes=[{"signed": False}], physOpen=True)]}])
    u = make()
    r = u.upload_patient_files("70013", scan("20991123_001.pdf"), scan("20991123_002.pdf"),
                               scan("20991123_003.pdf"), date_of_service="11/23/2099")
    ev = events(d)
    check("an unsigned op note in Physician → Op Notes: not closed, sign never clicked",
          r is True and "opnotes 11/23/2099" in ev and not any(e.startswith("sign-click") for e in ev)
          and ("70013", "no signed op note yet") in [(e["mrn"], e["reason"]) for e in u._load_unclosed()])

    # 6d. Close Unclosed Cases on it: still unsigned → left open; signed later → closed.
    u = make()
    check("Close Unclosed Cases: op note still unsigned → left open, sign never clicked",
          u._close_one_case("70013", "11/23/2099", check_op_note=True) is False
          and not any(e.startswith("sign-click") for e in events(d)))
    d.execute_script("current.cases[0].opnotes[0].signed = true;")
    u = make()
    check("…signed in SIS since: Close Unclosed Cases closes it",
          u._close_one_case("70013", "11/23/2099", check_op_note=True)
          and "signed 11/23/2099" in events(d))

    # 6e. A case page with no Physician section: can't tell → never closed.
    load(d, [{"name": "TESTER, QUY", "mrn": "70014", "dob": "02/03/1973",
              "cases": [case("11/24/2099", rows=[], noPhysician=True)]}])
    u = make()
    r = u.upload_patient_files("70014", scan("20991124_001.pdf"), scan("20991124_002.pdf"),
                               scan("20991124_003.pdf"), date_of_service="11/24/2099")
    ev = events(d)
    check("no Physician section: not closed, kept as 'no op note attachment'",
          r is True and not any(e.startswith("sign-click") for e in ev)
          and ("70014", "no op note attachment") in [(e["mrn"], e["reason"]) for e in u._load_unclosed()])

    # 6f. Signed but (nearly) blank: not counted. Two notes, the shown one unsigned and
    #     the other signed with content: its tab is opened and it counts.
    load(d, [{"name": "TESTER, RAE", "mrn": "70015", "dob": "02/03/1974",
              "cases": [case("11/25/2099", rows=[], opnotes=[{"signed": True, "words": 5}])]}])
    u = make()
    r = u.upload_patient_files("70015", scan("20991125_001.pdf"), scan("20991125_002.pdf"),
                               scan("20991125_003.pdf"), date_of_service="11/25/2099")
    ev = events(d)
    check("a signed op note with only 5 words of content: not closed, and the log says why",
          r is True and not any(e.startswith("sign-click") for e in ev)
          and any("only 5 word(s)" in l for l in u.logs)
          and ("70015", "no signed op note yet") in [(e["mrn"], e["reason"]) for e in u._load_unclosed()])
    load(d, [{"name": "TESTER, SAL", "mrn": "70016", "dob": "02/03/1975",
              "cases": [case("11/26/2099", rows=[], opnotes=[{"signed": False, "words": 80},
                                                            {"signed": True, "words": 60}])]}])
    u = make()
    r = u.upload_patient_files("70016", scan("20991126_001.pdf"), scan("20991126_002.pdf"),
                               scan("20991126_003.pdf"), date_of_service="11/26/2099")
    ev = events(d)
    check("two notes, the shown one unsigned: the signed one's tab is opened, it has content, case closed",
          r is True and "note-tab 1" in ev and "signed 11/26/2099" in ev
          and any("signed, 60 words" in l for l in u.logs))

    # 6g. A signed note whose text loads slowly (4 s) is still read and counts; one whose
    #     text never loads is "can't tell": not closed, with that reason.
    load(d, [{"name": "TESTER, TED", "mrn": "70017", "dob": "02/03/1976",
              "cases": [case("11/27/2099", rows=[], opnotes=[{"signed": True, "words": 60, "textLag": 4000}])]}])
    u = make()
    r = u.upload_patient_files("70017", scan("20991127_001.pdf"), scan("20991127_002.pdf"),
                               scan("20991127_003.pdf"), date_of_service="11/27/2099")
    check("a signed op note whose text takes 4 s to load: read, counted, case closed",
          r is True and "signed 11/27/2099" in events(d) and any("signed, 60 words" in l for l in u.logs))
    load(d, [{"name": "TESTER, UMA", "mrn": "70018", "dob": "02/03/1977",
              "cases": [case("11/28/2099", rows=[], opnotes=[{"signed": True, "words": 60, "textLag": -1}])]}])
    u = make()
    r = u.upload_patient_files("70018", scan("20991128_001.pdf"), scan("20991128_002.pdf"),
                               scan("20991128_003.pdf"), date_of_service="11/28/2099")
    ev = events(d)
    check("a signed op note whose text never loads: can't tell, not closed, no '0 words'",
          r is True and not any(e.startswith("sign-click") for e in ev)
          and any("didn't load in SIS — can't tell" in l for l in u.logs)
          and not any("0 word(s)" in l for l in u.logs)
          and ("70018", "op note text didn't load in SIS") in [(e["mrn"], e["reason"]) for e in u._load_unclosed()])

    # 6h. A plain close from the chart's case summary (Close Unclosed Cases for a case that
    #     failed to close, and the automatic close retry): SIS shows no home button there,
    #     so none is waited for. Before, this timed out after 8 s every time.
    load(d, [{"name": "TESTER, VAL", "mrn": "70019", "dob": "02/03/1978",
              "cases": [case("11/29/2099")]}])
    u = make()
    t0 = time.time()
    r = u._close_one_case("70019", "11/29/2099")
    took = time.time() - t0
    check(f"close from the case summary (no home button there): closed, no time-out ({took:.1f}s)",
          r is True and "signed 11/29/2099" in events(d)
          and any("already on the case summary" in l for l in u.logs)
          and not any("timed out" in l for l in u.logs) and took < 8)

    # 7. A name search that fits two patients: nobody is opened.
    load(d, [{"name": "SMITH, JOHN", "mrn": "70006", "dob": "01/01/1960", "cases": [case("11/22/2099")]},
             {"name": "SMITH, JOHNNY", "mrn": "70007", "dob": "02/02/1961", "cases": [case("11/22/2099")]}])
    u = make()
    wait = m.WebDriverWait(d, 10)
    box = u._find_search_box(wait); box.send_keys("smith, john")
    r = u._click_search_result(wait, "Smith, John")
    check("two patients fit a name search: neither is opened", r is False and not any(e.startswith("open") for e in events(d)))

    # 8. The date matches no case: nothing is uploaded.
    load(d, [{"name": "TESTER, FAY", "mrn": "70008", "dob": "03/03/1980", "cases": [case("11/23/2099")]}])
    u = make()
    try:
        r = u.upload_patient_files("70008", scan("20991124_001.pdf"), scan("20991124_002.pdf"),
                                   scan("20991124_003.pdf"), date_of_service="11/24/2099")
    except Exception as e:
        r = e
    check("no case on the scan's date: nothing uploaded",
          r is not True and not any(e.startswith("upload") for e in events(d)))

    # 8b. The attachment list is read in one browser call: the same rows and types
    #     as reading row by row, with a hidden row reading as "" both ways.
    load(d, [{"name": "TESTER, IDA", "mrn": "70011", "dob": "08/09/1975",
              "cases": [case("11/27/2099", rows=[{"type": t, "file": f"older_{i}"} for i, t in
                        enumerate(["Admission Order", "Authorization", "H & P", "Consent"] * 4)])]}])
    u = make(auto_close=False)
    u.upload_patient_files("70011", scan("20991127_001.pdf"), scan("20991127_002.pdf"),
                           scan("20991127_003.pdf"), date_of_service="11/27/2099")
    d.execute_script("document.querySelectorAll('#att tr')[2].style.display = 'none';")
    def both(fn):
        v = make(auto_close=False); one = fn(v)
        v._visible_texts = lambda how, sel: None          # the row-by-row way
        return one, fn(v)
    rows_one, rows_each = both(lambda v: v._attachment_rows_text(settle=0, timeout=0))
    types_one, types_each = both(lambda v: v._visible_attachment_types())
    check("attachment list read in one call = row by row (19 rows, one hidden)",
          rows_one == rows_each and len(rows_one) == 19 and rows_one.count("") == 1
          and types_one == types_each and len(types_one) == 7)

    # ── Pathology ──────────────────────────────────────────────────────────
    # 9. A report: found by name + DOB, put on the case nearest its collected
    #    date (within 7 days), uploaded to Specimen Results and marked Reviewed.
    gina = {"name": "TESTER, GINA", "mrn": "70009", "dob": "04/05/1970",
            "cases": [case("11/10/2099"), case("11/25/2099")]}
    load(d, [gina])
    rep = scan("SPEC_20991124_A.pdf")
    u = make(auto_close=False)
    wait = m.WebDriverWait(d, 15)
    t = time.time()
    r = u.process_path_patient(rep, "Tester, Gina 04/05/1970", wait, date_collected="11/24/2099")
    ev = events(d)
    check(f"Pathology report uploaded and reviewed ({time.time() - t:.1f}s)", r is True)
    check("…on the case nearest the collected date (11/25, not 11/10)",
          "report 11/25/2099 SPEC_20991124_A" in ev and "reviewed 11/25/2099 SPEC_20991124_A" in ev
          and not any(e.startswith("report 11/10") for e in ev))

    # 10. The same report again (a retry after Done): not uploaded a second time.
    u2 = make(auto_close=False); u2._path_uploaded = dict(u._path_uploaded)
    before = len([e for e in events(d) if e.startswith("report")])
    r = u2.process_path_patient(rep, "Tester, Gina 04/05/1970", wait, date_collected="11/24/2099")
    check("the same report again: not uploaded twice",
          len([e for e in events(d) if e.startswith("report")]) == before)

    # 11. The chart opened shows another DOB than the report: nothing uploaded.
    load(d, [gina])
    u = make(auto_close=False)
    r = u.process_path_patient(scan("SPEC_20991124_B.pdf"), "Tester, Gina 04/05/1971", wait,
                               date_collected="11/24/2099")
    check("chart DOB differs from the report's: nothing uploaded",
          r is False and not any(e.startswith("report") for e in events(d)))

    # 12. A PrimeNG pop-up appears over a chart and stays (as in a real run, where it
    #     took every click until closed by hand): the next patient's search closes it
    #     with its X, or with Escape when it has none, and goes on. Its own buttons
    #     are never clicked.
    for no_x, how in ((False, "x"), (True, "escape")):
        load(d, [{"name": "TESTER, IVY", "mrn": "70011", "dob": "02/03/1960", "dialog": "Patient Alerts",
                  "dialogNoX": no_x, "cases": [case("11/27/2099")]},
                 {"name": "TESTER, JON", "mrn": "70012", "dob": "02/03/1961", "cases": [case("11/27/2099")]}])
        u = make(auto_close=False)
        u._dismiss_blockers = lambda: None     # only the search box's own recovery is tested
        r1 = u.upload_patient_files("70011", scan("20991127_001.pdf"), scan("20991127_002.pdf"),
                                    scan("20991127_003.pdf"), date_of_service="11/27/2099")
        time.sleep(0.4)
        r2 = u.upload_patient_files("70012", scan("20991127_004.pdf"), scan("20991127_005.pdf"),
                                    scan("20991127_006.pdf"), date_of_service="11/27/2099")
        ev = events(d)
        check(f"pop-up left over a chart ({'no X' if no_x else 'with X'}): next search closes it "
              f"({how}) and uploads", r2 is True and f"dialog closed {how}" in ev and "open 70012" in ev)
        check("…its title is in the log and its OK button was never clicked",
              any("Patient Alerts" in l for l in u.logs) and "WRONG-dialog-button" not in ev)

    # 12b. A dim layer left behind with no pop-up in it (no X, Escape does nothing):
    #      hidden, so the next patient's search goes on.
    load(d, [{"name": "TESTER, MAX", "mrn": "70015", "dob": "02/03/1962", "maskOnly": True,
              "cases": [case("11/27/2099")]},
             {"name": "TESTER, NED", "mrn": "70016", "dob": "02/03/1963", "cases": [case("11/27/2099")]}])
    u = make(auto_close=False)
    u._dismiss_blockers = lambda: None
    u.upload_patient_files("70015", scan("20991127_011.pdf"), scan("20991127_012.pdf"),
                           scan("20991127_013.pdf"), date_of_service="11/27/2099")
    time.sleep(0.4)
    r2 = u.upload_patient_files("70016", scan("20991127_014.pdf"), scan("20991127_015.pdf"),
                                scan("20991127_016.pdf"), date_of_service="11/27/2099")
    check("a dim layer with no pop-up in it is hidden, and the next patient uploads",
          "mask only" in events(d) and r2 is True and "open 70016" in events(d))

    # 13. Show in SIS (run results): opens the patient's chart and changes nothing;
    #     a search that fits two patients is left open to pick from, nobody opened.
    load(d, [{"name": "TESTER, KAY", "mrn": "70013", "dob": "03/04/1955", "cases": [case("11/28/2099")]},
             {"name": "TESTER, LEO", "mrn": "70014", "dob": "03/04/1956", "cases": [case("11/28/2099")]}])
    u = make(auto_close=False)
    def show(search):
        u._show_in_sis(search)
        t = time.time()
        while u.__dict__.get("_showing_in_sis") and time.time() - t < 20:
            time.sleep(0.1)
    show("70013")
    ev = events(d)
    check("Show in SIS: the patient's chart is opened", "open 70013" in ev)
    check("…and nothing else happens (no case, upload or signing)",
          not any(e.startswith(("attachments", "upload", "signed", "UNSIGN", "override")) for e in ev))
    n_open = len([e for e in events(d) if e.startswith("open")])
    show("Tester")
    check("two patients fit: nobody is opened, the list stays open to pick from",
          len([e for e in events(d) if e.startswith("open")]) == n_open
          and d.execute_script("return document.querySelectorAll(\"[data-test-id='patient-search-bar-result']\").length") == 2)
    check("results rows: the search is the MRN or the Pathology search",
          U._row_search("Patient 3 · MRN 70013") == "70013" and U._row_search("MRN 70014") == "70014"
          and U._row_search("Search: Tester, Kay 03/04/1955") == "Tester, Kay 03/04/1955"
          and U._row_search("Patient 4") is None and U._row_search("") is None)
finally:
    d.quit()
print("\nALL PASS" if ok else "\nSOME FAILED")
