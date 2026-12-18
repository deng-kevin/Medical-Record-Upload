"""Op notes of a signed Physician department: SIS then shows "Signed" instead of the Op Notes
link, and the op note is in the department's printed report (a PDF). On the made-up SIS page
(tests/sis_mock.html) in headless Chrome; made-up patients and reports only."""
import os, sys, json, base64, tempfile, urllib.parse, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
from selenium import webdriver
U = m.MedicalRecordsUploader
# pdftotext, for printed reports: as at the program's start, unpacked from Setup on a new copy
POPPLER = sys.modules["uploader.poppler"].ensure_poppler() or ""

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
    # 6g2. The whole Physician department is signed (12-17): SIS shows "Signed" instead of
    #      the Op Notes link, and the op note is in the department's printed report.
    def report(mrn, date, body):
        """A one-page text PDF (made up), base64, laid out as SIS prints the department."""
        lines = [f"Page 1 of 1      TESTER, MADE UP, {mrn}, Female, DOB: 01/02/1970 (55 yrs)",
                 "History and Physical", "Signature: on file", f"Date of Service: {date}"] + body
        txt = "BT /F1 9 Tf 40 780 Td 12 TL " + " ".join(f"({l}) Tj T*" for l in lines) + " ET"
        objs = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
                "<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 800]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                f"<</Length {len(txt)}>>stream\n{txt}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Courier>>"]
        out, at = "%PDF-1.4\n", []
        for k, ob in enumerate(objs, 1):
            at.append(len(out)); out += f"{k} 0 obj{ob}endobj\n"
        x = len(out)
        out += "xref\n0 6\n0000000000 65535 f \n" + "".join(f"{a:010} 00000 n \n" for a in at)
        out += f"trailer<</Size 6/Root 1 0 R>>\nstartxref\n{x}\n%%EOF"
        return base64.b64encode(out.encode("latin-1")).decode()
    NOTE = ["Op Notes: GI - Colonoscopy", "Surgeon: Test Doctor, MD", "Findings: none",
            "Description of Procedure", " ".join(["word"] * 12), " ".join(["word"] * 12)]
    SIGN = ["Electronically Signed By: Test Doctor, MD, 11/30/2099 at 10:15"]
    ORDERS = ["Physician Orders Orders", "1. Made up order.", "Electronically Signed By: Test Doctor, MD, 11/30/2099 at 10:15"]
    for mrn, what, rep, closes, why in (
            ("70031", "a signed op note in it: closed", NOTE + SIGN + ORDERS, True, None),
            ("70032", "its op note unsigned (only the orders are): not closed", NOTE + ORDERS, False, "no signed op note yet"),
            ("70033", "a signed but blank op note: not closed", NOTE[:3] + SIGN, False, "no signed op note yet"),
            ("70034", "no op note in it: not closed", ORDERS, False, "no signed op note yet"),
            ("70035", "the report is another patient's: can't tell, not closed", "other", False, "the op note couldn't be read in SIS"),
            ("70036", "the report is another case's: can't tell, not closed", "date", False, "the op note couldn't be read in SIS")):
        pdf = (report("99999", "11/30/2099", NOTE + SIGN) if rep == "other" else
               report(mrn, "10/01/2099", NOTE + ["Electronically Signed By: Test Doctor, MD, 10/01/2099 at 10:15"])
               if rep == "date" else report(mrn, "11/30/2099", rep))
        load(d, [{"name": "TESTER, REP", "mrn": mrn, "dob": "01/02/1970",
                  "cases": [case("11/30/2099", rows=[], physReport=pdf)]}])
        u = make(); u._poppler_bin = POPPLER
        r = u.upload_patient_files(mrn, scan(f"{mrn}_001.pdf"), scan(f"{mrn}_002.pdf"),
                                   scan(f"{mrn}_003.pdf"), date_of_service="11/30/2099")
        ev = events(d)
        check(f"signed Physician department, {what}",
              r is True and "report 11/30/2099" in ev and "WRONG-copy-click" not in ev
              and ("signed 11/30/2099" in ev) == closes
              and any(e.startswith("sign-click") for e in ev) == closes
              and [e["reason"] for e in u._load_unclosed() if e["mrn"] == mrn] == ([why] if why else []))
    load(d, [{"name": "TESTER, REP", "mrn": "70031", "dob": "01/02/1970",
              "cases": [case("11/30/2099", rows=[], physReport=report("70031", "11/30/2099", NOTE + SIGN))]}])
    u = make(); u._poppler_bin = POPPLER
    check("…and Close Unclosed Cases closes such a case too",
          u._close_one_case("70031", "11/30/2099", check_op_note=True) and "signed 11/30/2099" in events(d))

    # The user's "Also accept op notes that aren't signed" (Close Unclosed Cases only).
    def close(mrn, unsigned_ok, **more):
        load(d, [{"name": "TESTER, UNS", "mrn": mrn, "dob": "01/02/1970",
                  "cases": [case("11/30/2099", rows=[], **more)]}])
        u = make(); u._poppler_bin = POPPLER
        r = u._close_one_case(mrn, "11/30/2099", check_op_note=True, unsigned_ok=unsigned_ok)
        return bool(r), "signed 11/30/2099" in events(d), u.logs
    DASH = ["Electronically Signed By: -"]       # as SIS prints an unsigned note
    rep = lambda mrn, body: report(mrn, "11/30/2099", body)
    check("report's op note 'Electronically Signed By: -': not ticked, left open",
          close("70041", False, physReport=rep("70041", NOTE + DASH + ORDERS))[:2] == (False, False))
    got = close("70041", True, physReport=rep("70041", NOTE + DASH + ORDERS))
    check("…ticked: closed, and the log says it is not signed",
          got[:2] == (True, True) and any("NOT signed, 31 words" in l for l in got[2]))
    check("…ticked, but the op note is blank: left open",
          close("70042", True, physReport=rep("70042", NOTE[:3] + DASH + ORDERS))[:2] == (False, False))
    check("…ticked, but another patient's report: left open",
          close("70043", True, physReport=rep("99999", NOTE + DASH + ORDERS))[:2] == (False, False))
    check("Op Notes form, unsigned with text: not ticked, left open",
          close("70044", False, opnotes=[{"signed": False, "words": 60}])[:2] == (False, False))
    got = close("70044", True, opnotes=[{"signed": False, "words": 60}])
    check("…ticked: closed, and the log says it is not signed",
          got[:2] == (True, True) and any("NOT signed, 60 words" in l for l in got[2]))
    check("…ticked, only 5 words: left open",
          close("70045", True, opnotes=[{"signed": False, "words": 5}])[:2] == (False, False))
    check("…ticked, no op note at all: left open", close("70046", True, opnotes=[])[:2] == (False, False))
    check("…ticked, the shown note blank and the other one has text: its tab is opened, closed",
          close("70047", True, opnotes=[{"signed": False, "words": 2}, {"signed": False, "words": 50}])[:2] == (True, True))
    check("…ticked, a signed blank note and an unsigned one with text: closed",
          close("70048", True, opnotes=[{"signed": False, "words": 50}, {"signed": True, "words": 2}])[:2] == (True, True))
finally:
    d.quit()
print("\nALL PASS" if ok else "\nSOME FAILED")
