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

def case(date, times=True, error=None, signed=False, rows=None, canceled=False):
    return {"date": date, "times": times, "error": error, "signed": signed, "canceled": canceled,
            "rows": rows if rows is not None else [{"type": "Signed Op Note", "file": "op_note"}]}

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

    # 3. Validation error with every phase time filled: Override is used.
    load(d, [{"name": "TESTER, CARL", "mrn": "70003", "dob": "05/06/1990",
              "cases": [case("11/19/2099", error="Missing items: nursing notes")]}])
    u = make()
    r = u.upload_patient_files("70003", scan("20991119_001.pdf"), scan("20991119_002.pdf"),
                               scan("20991119_003.pdf"), date_of_service="11/19/2099")
    ev = events(d)
    check("validation error, phase times complete: closed with Override",
          r is True and "error 11/19/2099" in ev and "override 11/19/2099" in ev)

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

    # 5. No Signed Op Note attached: uploaded, not closed, listed for Close Unclosed Cases.
    load(d, [{"name": "TESTER, EVA", "mrn": "70005", "dob": "09/10/1975",
              "cases": [case("11/21/2099", rows=[])]}])
    u = make()
    r = u.upload_patient_files("70005", scan("20991121_001.pdf"), scan("20991121_002.pdf"),
                               scan("20991121_003.pdf"), date_of_service="11/21/2099")
    ev = events(d)
    check("no op note attachment: uploaded, case not closed, sign never clicked",
          r is True and not any(e.startswith("sign-click") for e in ev))
    check("…listed as 'no op note attachment'",
          ("70005", "no op note attachment") in [(e["mrn"], e["reason"]) for e in u._load_unclosed()])

    # 6. Close Unclosed Cases on that patient once the op note is in SIS: it closes.
    d.execute_script("current.cases[0].rows.push({type: 'Signed Op Note', file: 'op'});")
    u = make()
    check("Close Unclosed Cases closes it (opened by MRN, case by date)", u._close_one_case("70005", "11/21/2099"))
    u._forget_unclosed("70005", "11/21/2099")
    check("…and it leaves the list", "70005" not in [e["mrn"] for e in u._load_unclosed()])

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
finally:
    d.quit()
print("\nALL PASS" if ok else "\nSOME FAILED")
