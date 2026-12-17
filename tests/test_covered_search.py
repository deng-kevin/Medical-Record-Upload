"""An SIS window left open over the page (Add Attachment) covered the search box, and
every patient after it failed ("element click intercepted"). The search now closes it
for sure, or reloads the page. Headless Chrome on a small local page; made-up values.
Run: python test_covered_search.py <path to medical_records_uploader.py>"""
import os, sys, time, tempfile, importlib.util
from selenium import webdriver
from selenium.webdriver.support.ui import WebDriverWait
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

page = os.path.join(tempfile.mkdtemp(prefix="covered_"), "sis.html")
open(page, "w", encoding="utf-8").write("""<!doctype html><html><body style="margin:0">
<input role="searchbox" style="position:absolute;top:10px;right:200px;width:300px" placeholder="Search">
<div style="height:2000px"></div>
<script>
window.clicks = 0;
function leftOpen(mode) {   // mode: 'cancel' works, 'stuck' ignores Cancel, 'saving' finishes by itself
  var m = document.createElement('div');
  m.className = 'modal fade addAttachmentModalClass in';
  m.style.cssText = 'position:fixed;inset:0;z-index:1050;display:block;background:rgba(0,0,0,.3)';
  m.innerHTML = '<h4 class="modal-title">Add Attachment</h4>'
    + '<button id="add_attch_cancel_icon">x</button>'
    + '<button id="add_attachment_cancel">Cancel</button>'
    + '<button id="add_attachment_save">' + (mode === 'saving' ? 'Saving...' : 'Done') + '</button>';
  document.body.appendChild(m);
  m.querySelector('#add_attachment_cancel').onclick = function () {
    window.clicks++; if (mode === 'cancel') m.remove(); };
  if (mode === 'saving') setTimeout(function () { m.remove(); }, 3000);
}
</script></body></html>""")

o = webdriver.ChromeOptions(); o.add_argument("--headless=new"); o.add_argument("--window-size=1400,900")
d = webdriver.Chrome(options=o)
try:
    def fresh(mode=None):
        d.get("file:///" + page.replace("\\", "/"))
        if mode:
            d.execute_script(f"leftOpen('{mode}')")
        u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
        u.driver, u.logs = d, []
        u.log = u.logs.append
        return u
    wait = WebDriverWait(d, 5)
    focused = lambda: d.execute_script("return document.activeElement && document.activeElement.getAttribute('role')") == "searchbox"

    u = fresh("cancel")
    box = u._click_search_box(wait)
    check("a window whose Cancel works: closed, and the search box is clicked",
          box is not None and focused() and any("closed the 'Add Attachment' window" in l for l in u.logs))

    u = fresh("stuck")
    t0 = time.time(); box = u._click_search_box(wait)
    check(f"a window that ignores Cancel (as on 12-17): the page is reloaded, then the search works "
          f"({time.time() - t0:.1f}s)",
          box is not None and focused() and any("reloaded the page" in l for l in u.logs))

    u = fresh("saving")
    box = u._click_search_box(wait)
    check("a window still saving: let finish (not cancelled, nothing reloaded), then the search works",
          box is not None and focused() and any("finish saving" in l for l in u.logs)
          and not any("reloaded" in l for l in u.logs))

    u = fresh()
    check("nothing open: nothing done", u._clear_open_modal() == "" and u._click_search_box(wait) is not None
          and not u.logs)
finally:
    d.quit()
print("\nALL PASS" if ok else "\nSOME FAILED")
