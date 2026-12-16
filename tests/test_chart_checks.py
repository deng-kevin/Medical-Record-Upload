"""Pathology chart checks, on made-up pages in headless Chrome:
- the opened chart must not show a different DOB than the report's;
- Specimen Results open on ANOTHER case of the patient is told apart from this case's."""
import os, sys, tempfile, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
from selenium import webdriver
from selenium.webdriver.common.by import By
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

def page(d, body):
    f = os.path.join(tempfile.mkdtemp(), "p.html")
    open(f, "w", encoding="utf-8").write("<html><body>" + body + "</body></html>")
    d.get("file:///" + f.replace("\\", "/"))

o = webdriver.ChromeOptions(); o.add_argument("--headless=new")
d = webdriver.Chrome(options=o)
try:
    u = U.__new__(U); u.driver = d; u.logs = []; u.log = u.logs.append
    S = "Doe, Jane 01/05/1970"
    page(d, "<h3>DOE, JANE</h3><div>DOB: 01/05/1970 (56 yrs)</div>")
    check("chart shows the report's DOB: no conflict", u._chart_conflicts_with_dob(S) is False)
    page(d, "<h3>DOE, JANE</h3><div>DOB: 1/5/1970</div>")
    check("same date written without zeros: no conflict", u._chart_conflicts_with_dob(S) is False)
    page(d, "<h3>DOE, JANE</h3><div>Date of Birth: 03/09/1981</div>")
    check("chart shows another DOB: stop", u._chart_conflicts_with_dob(S) is True
          and "not the report's" in u._last_failure_hint)
    page(d, "<h3>DOE, JANE</h3><div>Born 03/09/1981</div><div>Case 01/02/2099</div>")
    check("no DOB label on the page: nothing to check (as before)", u._chart_conflicts_with_dob(S) is False)
    page(d, "<div>DOB: 03/09/1981</div><div>DOB: 01/05/1970</div>")
    check("several DOB labels, one is the report's: no conflict", u._chart_conflicts_with_dob(S) is False)
    check("chart ID search: nothing to check", u._chart_conflicts_with_dob("12345") is False)

    two_cases = """
      <case-details id="a"><div class="panel-default" id="pa">case A
        {a}</div></case-details>
      <case-details id="b"><div class="panel-default" id="pb">case B
        {b}</div></case-details>"""
    sr = '<button id="sr_add_attachment_btn">Add</button>'
    page(d, two_cases.format(a=sr, b=""))
    pa, pb = d.find_element(By.ID, "pa"), d.find_element(By.ID, "pb")
    check("Specimen Results open in this case: 'mine' (left open, as before)", u._specimen_results_case(pa) == "mine")
    check("…seen from the other case: 'other' (this case's is opened)", u._specimen_results_case(pb) == "other")
    page(d, '<div id="side">' + sr + '</div>' + two_cases.format(a="", b=""))
    check("Specimen Results outside any case block: 'unknown' (as before)",
          u._specimen_results_case(d.find_element(By.ID, "pa")) == "unknown")
finally:
    d.quit()
print("\nALL PASS" if ok else "\nSOME FAILED")
