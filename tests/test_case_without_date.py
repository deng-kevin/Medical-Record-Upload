"""Choosing the case when a pathology report has no readable collected date."""
import os, sys, importlib.util
from datetime import date, timedelta
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def d(days_ago):
    return (date.today() - timedelta(days=days_ago)).strftime("%m/%d/%Y")

class Span:
    def __init__(s, t): s.text = t
class Panel:
    def __init__(s, when, score=6, canceled=False):
        s.when, s.score, s.canceled = when, score, canceled
    def find_elements(s, by, sel):
        if "date-info" in sel: return [Span(s.when)]
        if "canceled-badge" in sel: return [Span("Canceled")] if s.canceled else []
        if "phase-of-care" in sel: return [object()] * min(s.score, 3)
        if "time-data" in sel: return [object()] * max(0, s.score - 3)
        return []
class Driver:
    def __init__(s, panels): s.panels = panels
    def find_element(s, by, sel): raise m.NoSuchElementException("no past section")
    def find_elements(s, by, sel): return s.panels

def pick(panels, report=None):
    u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
    u.logs = []; u.log = u.logs.append
    u.driver = Driver(panels)
    u.report_date_cache = {"f.pdf": report} if report else {}
    u._no_date_picks = {}
    u._current_search_string = "Doe, Jane 01/01/1970"
    u._pick_best_case_panel = lambda: panels[0] if panels else None
    chosen = u._pick_case_without_date("f.pdf")
    return chosen, u._no_date_picks.get("f.pdf"), u.logs

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

old, recent = Panel(d(40)), Panel(d(5))
c, flag, _ = pick([old, recent])
check("most recent case that took place is chosen", c is recent)
check("file is flagged for a check, with 1 other possible case", flag and flag[0] == d(5) and flag[1] == 1)

future = Panel(d(-3), score=0)
c, _, _ = pick([old, recent, future])
check("a future case is never chosen", c is recent)

c, _, _ = pick([old, Panel(d(2), canceled=True)])
check("a canceled case is never chosen", c is old)

c, _, _ = pick([old, Panel(d(1), score=0)])
check("a case with nothing recorded loses to one that took place", c is old)

after = Panel(d(1))
c, _, lg = pick([old, recent, after], report=d(3))
check("report date rules out a case AFTER it (picks the one before)", c is recent)

c, _, lg = pick([Panel(d(1))], report=d(30))
check("if the report date would rule out every case, the limit is ignored",
      c is not None and any("ignoring that limit" in l for l in lg))

c, flag, _ = pick([recent])
check("single case: chosen, flagged with 0 others", c is recent and flag[1] == 0)

c, flag, lg = pick([Panel("")])
check("no dated case at all: falls back to most active panel and is flagged",
      c is not None and flag and flag[0] == "(undated)")

u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
check("report-date reader ignores implausible years", u._latest_plausible_date(["06/15/2026", "01/01/2019"]) in ("06/15/2026", None))
check("report-date reader keeps the latest plausible date",
      u._latest_plausible_date([d(10), d(3)]) == d(3))
print("\nALL PASS" if ok else "\nSOME FAILED")
