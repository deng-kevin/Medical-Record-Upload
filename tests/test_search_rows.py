import os, importlib.util, sys, time
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
class Row:
    def __init__(s, page, i, txt): s.p, s.i, s._t = page, i, txt
    def is_displayed(s): return s.p.shown(s.i)
    @property
    def text(s): return s._t
class Page:
    def __init__(s, old_hidden, new_after, new_rows):
        s.t0 = time.time(); s.old, s.after, s.new = old_hidden, new_after, new_rows; s.clicked = None
    def shown(s, i): return i >= s.old and time.time() - s.t0 > s.after
    def find_elements(s, by, v):
        rows = [Row(s, i, "old row") for i in range(s.old)]
        if time.time() - s.t0 > s.after: rows += [Row(s, s.old + j, t) for j, t in enumerate(s.new)]
        return rows
    def execute_script(s, js, *a):
        if "click" in js: s.clicked = a[0]._t
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader); u.logs = []; u.log = u.logs.append
ok = True
def chk(n, c):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n)
u.driver = Page(40, 1.2, ["DOE, JANE 12345 Female"]); t = time.time()
r = u._click_search_result(None, "Doe, Jane 01/01/1970")
chk("40 hidden old rows + new row after 1.2s -> waits and clicks the new row", r and u.driver.clicked.startswith("DOE"))
print(f"  took {time.time()-t:.1f}s")
u.driver = Page(0, 0.0, ["DOE, JANE 12345 Female"]); t = time.time()
r = u._click_search_result(None, "12345")
chk("normal search -> clicks within ~0.5s", r and time.time() - t < 0.8)

# A lone row is checked before it is clicked (Pathology has no later check).
class Redraw(Page):
    """One row of the previous patient, replaced by the right row after `swap` s."""
    def __init__(s, old_text, new_text, swap):
        super().__init__(0, 0.0, [old_text]); s.old_text, s.new_text, s.swap = old_text, new_text, swap
    def find_elements(s, by, v):
        txt = s.new_text if (s.swap is not None and time.time() - s.t0 > s.swap) else s.old_text
        return [Row(s, 0, txt)]
u.driver = Redraw("ROE, RICHARD 02/02/1960 Male", None, None)
r = u._click_search_result(None, "Doe, Jane 01/01/1970")
chk("the only row is another patient (no DOB, no last name): not clicked",
    r is False and u.driver.clicked is None and "doesn't match" in u._last_failure_hint)
u.driver = Redraw("ROE, RICHARD 02/02/1960 Male", "DOE, JANE 01/01/1970 Female", 0.5)
r = u._click_search_result(None, "Doe, Jane 01/01/1970")
chk("the previous patient's row, redrawn in time: the right row is clicked",
    r is True and u.driver.clicked.startswith("DOE"))
u.driver = Redraw("DOEE, JAEN 01/01/1970 Female", None, None)
r = u._click_search_result(None, "Doe, Jane 01/01/1970")
chk("a lone row with the DOB (name spelled differently in SIS): clicked", r is True)
u.driver = Redraw("SMITH, ANN 67890 Female", None, None)
r = u._click_search_result(None, "12345")
chk("ID search: the lone row is used, as before (Records checks the chart's MRN next)", r is True)

print("\nALL PASS" if ok else "\nSOME FAILED")
