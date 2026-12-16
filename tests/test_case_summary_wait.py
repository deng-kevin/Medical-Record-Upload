"""After the home button, closing a case waits for proof the case summary is ready
(the Add Attachment button gone, case dates there and steady) instead of always
1.5 s, and never longer than the old 1.5 s. Made-up pages in headless Chrome."""
import os, sys, time, tempfile, importlib.util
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

PANEL = ('<div class="panel-default ng-isolate-scope"><div class="row date-info">'
         '<span class="ng-binding">%s</span></div></div>')
def page(d, leave_after, panels_after, second_date_after=None):
    """Attachments view, swapped for the case summary on a timer (ms)."""
    js = f"""
    setTimeout(function () {{ document.getElementById('att').remove(); }}, {leave_after});
    setTimeout(function () {{ document.getElementById('cases').innerHTML = '{PANEL % "01/02/2099"}'; }}, {panels_after});
    """ + (f"""setTimeout(function () {{ document.getElementById('cases').innerHTML += '{PANEL % "03/04/2099"}'; }},
         {second_date_after});""" if second_date_after else "")
    f = os.path.join(tempfile.mkdtemp(), "p.html")
    open(f, "w", encoding="utf-8").write(
        f"<html><body><div id='att'><button>Add Attachment</button></div><div id='cases'></div>"
        f"<script>{js if leave_after >= 0 else ''}</script></body></html>")
    d.get("file:///" + f.replace("\\", "/"))
    return d.find_element(By.XPATH, "//button[contains(text(), 'Add Attachment')]")

o = webdriver.ChromeOptions(); o.add_argument("--headless=new")
d = webdriver.Chrome(options=o)
try:
    u = U.__new__(U); u.driver = d
    btn = page(d, 200, 300)
    w = u._wait_case_summary(btn)
    check(f"page ready at 0.3 s: done once steady ({w:.2f}s, was always 1.5)", 0.6 <= w <= 1.1)
    btn = page(d, 200, 300, second_date_after=600)
    w = u._wait_case_summary(btn)
    check(f"a second case appears later: waits until the list holds steady ({w:.2f}s)", w >= 0.95)
    btn = page(d, -1, 0)
    w = u._wait_case_summary(btn)
    check(f"the Attachments page never leaves: the old 1.5 s, no more ({w:.2f}s)", 1.45 <= w <= 1.8)
    btn = page(d, 100, 99999)
    w = u._wait_case_summary(btn)
    check(f"no case dates show: the old 1.5 s, no more ({w:.2f}s)", 1.45 <= w <= 1.8)
    t = time.time(); w = u._wait_case_summary(None)
    check("no button to watch: the old 1.5 s", abs(w - 1.5) < 0.01 and time.time() - t >= 1.45)
    # The Past cases section: opened, then waited for only until it reads open.
    def past(d, flips):
        f = os.path.join(tempfile.mkdtemp(), "past.html")
        open(f, "w", encoding="utf-8").write(
            "<html><body><h4 class='past-future-title' onclick=\"" +
            ("setTimeout(function(){document.getElementById('i').className='glyphicon glyphicon-minus';},100)"
             if flips else "window.clicked=1") +
            "\">Past <i id='i' class='glyphicon glyphicon-plus'></i></h4></body></html>")
        d.get("file:///" + f.replace("\\", "/"))
    past(d, True); t = time.time(); u._open_past_cases(); w = time.time() - t
    icon = d.find_element(By.ID, "i").get_attribute("class")
    check(f"Past cases opened and waited for only until open ({w:.2f}s, was 0.5)",
          "minus" in icon and w < 0.45)
    t = time.time(); u._open_past_cases(); w = time.time() - t
    check(f"already open: not clicked again, no wait ({w:.2f}s)",
          w < 0.2 and "minus" in d.find_element(By.ID, "i").get_attribute("class"))
    past(d, False); t = time.time(); u._open_past_cases(); w = time.time() - t
    check(f"Past section that never reads open: the old 0.5 s, no more ({w:.2f}s)", 0.45 <= w <= 0.75)
    d.get("about:blank"); t = time.time(); u._open_past_cases(); w = time.time() - t
    check(f"no Past section on the page: no wait ({w:.2f}s)", w < 0.2)
finally:
    d.quit()
print("\nALL PASS" if ok else "\nSOME FAILED")
