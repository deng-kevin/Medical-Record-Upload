"""Finding the case by date never picks a canceled case while a live one has the
same date, and the nearest-date fallback (Pathology) skips canceled cases."""
import os, sys, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

class T:
    def __init__(self, text): self.text = text
class Panel:
    """A case panel: its date, a Canceled badge or not, and how much is recorded."""
    def __init__(self, name, date, canceled=False, score=0, broken=False):
        self.name, self.date, self.canceled, self.score, self.broken = name, date, canceled, score, broken
    def find_elements(self, by, sel):
        if self.broken:
            raise RuntimeError("panel can't be read")
        if "date-info" in sel: return [T(self.date)]
        if "canceled" in sel: return [T("Canceled")] if self.canceled else []
        if "completed" in sel: return [T("")] * self.score
        return []
class Driver:
    def __init__(self, panels): self.panels = panels
    def find_element(self, by, sel): raise RuntimeError("no Past section")
    def find_elements(self, by, sel): return self.panels
def find(panels, date, closest=False):
    u = U.__new__(U); u.logs = []; u.log = u.logs.append
    u.driver = Driver(panels)
    got = u._find_panel_by_date(date, closest_fallback=closest)
    return (got.name if got else None), u.logs

name, logs = find([Panel("canceled", "03/04/2099", canceled=True), Panel("rebooked", "03/04/2099", score=3)], "03/04/2099")
check("canceled and rebooked on the same date: the rebooked case", name == "rebooked" and any("canceled" in l for l in logs))
name, _ = find([Panel("rebooked", "03/04/2099"), Panel("canceled", "03/04/2099", canceled=True)], "03/04/2099")
check("…whatever the order on screen", name == "rebooked")
name, logs = find([Panel("only", "03/04/2099", canceled=True)], "03/04/2099")
check("only a canceled case on that date: used, with a warning (as before)", name == "only" and any("canceled" in l for l in logs))
name, _ = find([Panel("a", "03/04/2099", score=1), Panel("b", "03/04/2099", score=6)], "03/04/2099")
check("two live cases on the date: the one with the most recorded", name == "b")
name, _ = find([Panel("other", "03/01/2099")], "03/04/2099")
check("no case on the date: None (Records)", name is None)
name, _ = find([Panel("near canceled", "03/05/2025", canceled=True), Panel("live", "03/01/2025")], "03/04/2025", closest=True)
check("nearest-date fallback skips a canceled case", name == "live")
name, logs = find([Panel("far", "02/01/2025")], "03/04/2025", closest=True)
check("nearest case more than 7 days away: not used", name is None and any("not using it" in l for l in logs))
name, _ = find([Panel("broken", "", broken=True), Panel("good", "03/04/2099")], "03/04/2099")
check("a panel that can't be read is skipped, not the whole search", name == "good")
name, _ = find([Panel("undated", ""), Panel("good", "3/4/2099")], "03/04/2099")
check("dates compared as dates (3/4/2099 = 03/04/2099)", name == "good")
from datetime import date, timedelta
fmt = lambda d: d.strftime("%m/%d/%Y")
today = date.today()
name, _ = find([Panel("booked later", fmt(today + timedelta(days=2))), Panel("past", fmt(today - timedelta(days=5)))],
               fmt(today - timedelta(days=1)), closest=True)
check("nearest-date fallback: a case booked after today is never used, even when nearer", name == "past")

# The newest case (no printed date) is the one the later steps find by that date.
u = U.__new__(U); u.logs = []; u.log = u.logs.append
u._open_past_cases = lambda: None
u.driver = Driver([Panel("stub", "03/04/2025", score=0), Panel("real", "03/04/2025", score=5),
                   Panel("older", "01/02/2025", score=6)])
p, text = u._most_recent_case_panel()
check("two cases on the newest date: the same one Un-Sign and the close will use", p.name == "real" and text == "03/04/2025")
print("\nALL PASS" if ok else "\nSOME FAILED")
