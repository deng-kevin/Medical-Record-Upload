import os, importlib.util, sys, re
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
class Row:
    def __init__(s, t): s.text = t
    def is_displayed(s): return True
class Box:
    def __init__(s, pg): s.pg = pg
    def click(s): pass
    def send_keys(s, k):
        if k in (m.Keys.CONTROL + 'a', m.Keys.DELETE): s.pg.q = ""
        else: s.pg.q += k
class Page:
    def __init__(s, db): s.db, s.q, s.clicked = db, "", None
    def find_elements(s, by, v):
        q = s.q.strip().lower()
        if not q or re.search(r"\d", q): return []          # full name+DOB search: nobody
        if "," in q:
            ln, fi = [x.strip() for x in q.split(",", 1)]
            if len(fi) > 1: return []                      # full first name: nobody (OCR slip)
            hits = [t for t in s.db if t.lower().startswith(ln + ", " + fi)]
        else:
            hits = [t for t in s.db if t.lower().startswith(q)]
        return [Row(t) for t in hits[:40]]                   # SIS shows at most 40
    def execute_script(s, js, *a):
        if "click" in js and a: s.clicked = a[0].text
def run(db, search):
    u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader); u.logs = []; u.log = u.logs.append
    u.driver = Page(db); u._find_search_box = lambda w: Box(u.driver)
    return u._path_search_by_last_name(None, search), u.driver.clicked, u.logs
ok = True
def chk(n, c):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n)
db = ["ZOLLER, CLIVE 70001 Male, 03/14/1950 (71 yrs)", "ZOLLER, MAE 12345 Female, 03/01/1960 (66 yrs)",
      "ZOLLER, CLIVE 70009 Male, 01/01/1980 (46 yrs)"]
r, c, _ = run(db, "Zoller, Cive 03/14/1950");      chk("OCR 'Cive' -> picks ZOLLER, CLIVE with matching DOB", r and c.startswith("ZOLLER, CLIVE 70001"))
r, c, _ = run(db, "Zoller, Amy 03/14/1950");       chk("different first name, same DOB -> no pick", not r and c is None)
r, c, _ = run(db, "Zoller, Clive 03/15/1950");     chk("DOB off by one day -> no pick", not r and c is None)
db2 = db + ["ZOLLER, CLIVE J 70005 Male, 03/14/1950 (71 yrs)"]
r, c, lg = run(db2, "Zoller, Cive 03/14/1950");    chk("two close matches -> not guessing", not r and c is None and any("not guessing" in l for l in lg))
r, c, _ = run(db, "70001");                       chk("chart-ID search -> no fallback", not r and c is None)
r, c, _ = run(["BRANDT, CARL 1 Male, 05/05/1985 (41 yrs)"], "Brandt , Carl 05/05/1985"); chk("spaces around comma handled", r)
r, c, _ = run(["HOLM, MEI LAN 2 Female, 07/07/1940 (86 yrs)"], "Holm, Mei Lun 07/07/1940"); chk("multi-word first name with OCR slip", r)
big = [f"GARDNER, ANA{i} {10000+i} Female, 01/01/1970 (56 yrs)" for i in range(45)] + ["GARDNER, IRMA V 70002 Female, 02/02/1962 (63 yrs)"]
r, c, lg = run(big, "Gardner, Irmo V 02/02/1962")
chk("common surname (list full at 40) -> narrows with 'Last, I' and picks the right row", r and c.startswith("GARDNER, IRMA V") and any("narrowing" in l for l in lg))
r, c, lg = run(big, "Gardner, Ana3 01/01/1970")
chk("narrowing still refuses when several rows match", not r or c.startswith("GARDNER, ANA3 "))
print("\nALL PASS" if ok else "\nSOME FAILED")
