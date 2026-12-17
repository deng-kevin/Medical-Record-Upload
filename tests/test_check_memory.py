"""What Check Files found is remembered across restarts (app/data/check_results.json):
the MRN or search, its dates, what you typed, and the SIS check. A restarted program
doesn't read those scans again, ask again, or look those patients up in SIS again.
A changed scan is read fresh, another mode doesn't use it, a patient left out in
"Check in SIS" is looked up again, and only Clear History forgets it all.
Made-up files and values; SIS and the scan reading are faked."""
import os, sys, json, time, queue, types, tempfile, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
U = m.MedicalRecordsUploader

def set_everywhere(name, value):
    for mm in [m] + [v for k, v in sorted(sys.modules.items()) if k.startswith("uploader.")]:
        if hasattr(mm, name):
            setattr(mm, name, value)
set_everywhere("WebDriverWait", lambda d, t, **kw: types.SimpleNamespace(until=lambda c: True))
# The program's waits are skipped; this test's own time module stays real.
fast_time = types.SimpleNamespace(**{k: getattr(time, k) for k in dir(time) if not k.startswith("_")})
fast_time.sleep = lambda s: None
set_everywhere("time", fast_time)

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

class Var:
    def __init__(s, v): s.v = v
    def get(s): return s.v
    def set(s, v): s.v = v

data = tempfile.mkdtemp(prefix="memdata_")
folder = tempfile.mkdtemp(prefix="memscans_")
for i in range(9):                                     # 3 Records patients
    open(os.path.join(folder, f"scan_{i:03d}.pdf"), "wb").write(b"%PDF made-up")
FACES = ["scan_000.pdf", "scan_003.pdf", "scan_006.pdf"]
READ = {"scan_000.pdf": "70001", "scan_003.pdf": None, "scan_006.pdf": "70003"}   # one unreadable
CHARTS = {"70001": ["12/01/2099"], "70002": ["12/02/2099"], "70003": ["12/03/2099"]}
DATES = {"scan_000.pdf": "12/01/2099", "scan_003.pdf": "12/02/2099", "scan_006.pdf": "12/03/2099"}

def make(answers=(), mode="Records", charts=CHARTS):
    """A fresh program object, as after a restart (same data folder)."""
    u = U.__new__(U)
    u.logs = []; u.log = u.logs.append
    u._data_dir = data
    u.mode, u.test_mode = Var(mode), Var(False)
    u.batch_folder = u._check_folder = folder
    u.mrn_cache, u.dos_cache, u.date_collected_cache, u.report_date_cache = {}, {}, {}, {}
    u._processed_files, u._check_stop, u._no_date_picks = set(), False, {}
    u._check_left_out, u._typed_now, u._sis_confirmed = set(), set(), set()
    u._ocr_stories = {}
    u._sis_check_on = True
    u.reads, u.asked, u.lookups = [], [], []
    def scan_one(md, fp):
        u.reads.append(os.path.basename(fp))
        mrn = READ[os.path.basename(fp)]
        who = (("TESTER", "ANNA"), "03/04/1955") if os.path.basename(fp) == "scan_000.pdf" else None
        return {"result": mrn, "date": DATES[os.path.basename(fp)], "report_date": None,
                "lines": [], "raw": "made-up text", "who": who}
    u._scan_one = scan_one
    u._ocr_workers = lambda: 1
    u._groups_shifted = lambda kinds: False
    u._write_ocr_debug = lambda: ""
    u._ui = lambda f, *a, **k: None
    u._log_banner = lambda t: u.logs.append(t)
    u.check_status_label = types.SimpleNamespace(config=lambda **k: None)
    u._mrn_response_q = queue.Queue()
    class Q:
        def put(q, item):
            u.asked.append(item[0])
            u._mrn_response_q.put(answers[len(u.asked) - 1] if len(u.asked) <= len(answers) else None)
    u._mrn_request_q = Q()
    # SIS, faked: a search opens the chart with that MRN; the case is there by date.
    page = types.SimpleNamespace(opened=None)
    u.driver = page
    u._sis_ready = lambda: True
    u._dismiss_blockers = lambda: None
    class Box:
        def click(s): pass
        def send_keys(s, k): pass
    u._find_search_box = lambda w: Box()
    def click_result(w, text, dob=None):
        u.lookups.append(text)
        if text in charts:
            page.opened = text; return True
        u._last_failure_hint = "The search dropdown opened but had no visible patient."
        return False
    u._click_search_result = click_result
    u._chart_conflicts_with_mrn = lambda mrn: False
    u._find_panel_by_date = lambda d, closest_fallback=False: (
        object() if d in charts.get(page.opened, []) else None)
    u._log_open_panel_dates = lambda: list(charts.get(page.opened, []))
    u._most_recent_case_panel = lambda: (None, None)
    return u

def run_check(u):
    u._do_check_files()
    return u

# 1. First Check Files: 2 scans read, 1 unreadable (you type 70002), all 3 found in SIS.
u = run_check(make(answers=["70002"]))
check("first Check Files: every facesheet read, the unreadable one asked about",
      sorted(u.reads) == FACES and u.asked == ["scan_003.pdf"] and u.check_files_complete)
check("…all 3 looked up in SIS", sorted(u.lookups) == ["70001", "70002", "70003"])
saved = json.load(open(os.path.join(data, "check_results.json"), encoding="utf-8"))["files"]
check("…saved: 3 scans, the typed one marked, each with its SIS check",
      len(saved) == 3 and sum(1 for e in saved.values() if e.get("typed")) == 1
      and all(e.get("sis") for e in saved.values()))

# 2. After a restart: nothing read, nothing asked, nobody looked up again; same results.
u2 = run_check(make())
fp = lambda n: os.path.join(folder, n)
check("after a restart: no scan read again, nothing asked, no SIS lookups",
      u2.reads == [] and u2.asked == [] and u2.lookups == [] and u2.check_files_complete)
check("…the facesheet's name and DOB come back too (to find its MRN by name if it's ever needed)",
      u2.__dict__.get("facesheet_who", {}).get(fp("scan_000.pdf")) == (("TESTER", "ANNA"), "03/04/1955"))
check("…the run gets the same MRNs and dates, including the one you typed",
      [u2.mrn_cache[fp(n)] for n in FACES] == ["70001", "70002", "70003"]
      and [u2.dos_cache[fp(n)] for n in FACES] == [DATES[n] for n in FACES])
check("…and the log says they were remembered",
      sum("remembered from" in l for l in u2.logs) == 3 and any("(you typed it)" in l for l in u2.logs)
      and any("3/3 patient(s) and cases found (remembered)" in l for l in u2.logs))

# 3. A rescanned file (changed) is read again. Its SIS check still counts when it reads
#    the same MRN and date (SIS checked that search and case), and is redone when not.
time.sleep(1.1)
open(fp("scan_006.pdf"), "ab").write(b" rescanned")
u3 = run_check(make())
check("a changed scan is read again (the others aren't); same MRN and date: SIS not asked again",
      u3.reads == ["scan_006.pdf"] and u3.lookups == [] and u3.asked == [])
time.sleep(1.1)
open(fp("scan_006.pdf"), "ab").write(b" again")
DATES["scan_006.pdf"] = "12/04/2099"; CHARTS["70003"].append("12/04/2099")
u3b = run_check(make())
check("…a rescan that reads another date is looked up in SIS again",
      u3b.reads == ["scan_006.pdf"] and u3b.lookups == ["70003"])

# 4. The other mode doesn't use Records' results.
check("Pathology doesn't use what Records found", make(mode="Pathology")._remembered("Pathology", fp("scan_000.pdf")) is None)

# 5. A patient skipped in "Check in SIS" (left out) is looked up again next time.
gone = {k: v for k, v in CHARTS.items() if k != "70001"}
u5 = run_check(make(answers=[""], charts=gone))      # 70001's chart missing now: you Skip it
check("a patient found in SIS before (same search and date) isn't looked up again",
      "70001" not in u5.lookups and not u5.asked)
entry = json.load(open(os.path.join(data, "check_results.json"), encoding="utf-8"))["files"]
k1 = os.path.normcase(os.path.abspath(fp("scan_000.pdf")))
entry[k1]["sis"] = None                                # as if never confirmed
json.dump({"version": 1, "files": entry}, open(os.path.join(data, "check_results.json"), "w", encoding="utf-8"))
u6 = run_check(make(answers=[""], charts=gone))
check("a patient not confirmed is looked up; skipped in 'Check in SIS' -> left out of the run",
      "70001" in u6.lookups and fp("scan_000.pdf") in u6._check_left_out)
u7 = run_check(make(answers=[""], charts=CHARTS))
check("…and next time it is looked up again (not remembered as found)", "70001" in u7.lookups)

# 6. Clear History forgets it all: the next Check Files reads and asks again.
c = make()
c._processed_path = os.path.join(data, "processed_files.json")
c._processed_files, c._processed_entries = set(), []
c.clear_processed_history()
check("Clear History removes what Check Files found, and the log says so",
      not os.path.exists(os.path.join(data, "check_results.json"))
      and any("forgotten too" in l for l in c.logs))
u8 = run_check(make(answers=["70002"]))
check("…the next Check Files reads every scan and asks again",
      sorted(u8.reads) == FACES and u8.asked == ["scan_003.pdf"])

# 7. Uploaded files are skipped as before, and a broken memory file never stops Check Files.
open(os.path.join(data, "check_results.json"), "w").write("{not json")
u9 = make(); u9._processed_files = {fp("scan_000.pdf")}
run_check(u9)
check("an unreadable memory file: Check Files still runs (reads the scans), with a note",
      u9.check_files_complete and "scan_003.pdf" in u9.reads and "scan_000.pdf" not in u9.reads
      and any("could not be read" in l for l in u9.logs))

# 8. Stop at a question keeps what was read: the next Check Files doesn't read those again.
os.remove(os.path.join(data, "check_results.json"))
us = run_check(make(answers=["__STOP__"]))
saved = json.load(open(os.path.join(data, "check_results.json"), encoding="utf-8"))["files"]
check("Stop at the question: the scans read so far are saved",
      us.asked == ["scan_003.pdf"] and not getattr(us, "check_files_complete", False)
      and {os.path.basename(k) for k in saved} == {"scan_000.pdf", "scan_006.pdf"})
u10 = run_check(make(answers=["70002"]))
check("…the next Check Files reads only the one that was asked about",
      u10.reads == ["scan_003.pdf"])
check("a remembered MRN you typed is still treated as typed (never swapped by name)",
      fp("scan_003.pdf") in run_check(make())._typed_now)

# 9. A folder that can't be reached now (an unplugged drive) keeps its entries; a scan
#    gone from a folder that is there is dropped.
mem = json.load(open(os.path.join(data, "check_results.json"), encoding="utf-8"))["files"]
offline = os.path.normcase(os.path.abspath(os.path.join(folder + "_unplugged", "x_001.pdf")))
gone_here = os.path.normcase(os.path.abspath(fp("deleted_001.pdf")))
old_off = os.path.normcase(os.path.abspath(os.path.join(folder + "_unplugged", "x_004.pdf")))
base = dict(next(iter(mem.values())))
mem[offline] = dict(base, when=time.strftime("%Y-%m-%d %H:%M"))
mem[gone_here] = dict(base, when=time.strftime("%Y-%m-%d %H:%M"))
mem[old_off] = dict(base, when="2020-01-01 09:00")
json.dump({"version": 1, "files": mem}, open(os.path.join(data, "check_results.json"), "w", encoding="utf-8"))
run_check(make())
after = json.load(open(os.path.join(data, "check_results.json"), encoding="utf-8"))["files"]
check("an unreachable folder's entries are kept; a deleted scan's and a long-gone folder's are dropped",
      offline in after and gone_here not in after and old_off not in after)
print("\nALL PASS" if ok else "\nSOME FAILED")
