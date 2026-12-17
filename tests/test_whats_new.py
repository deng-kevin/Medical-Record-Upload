"""At start-up the log lists the changelog entries added since the program was
last opened (made-up changelog; nothing is written to the real settings)."""
import os, sys, tempfile, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("u", os.path.join(HERE, "..", "app", "medical_records_uploader.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__

ok = True
def check(name, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + name)
    ok = ok and bool(cond)

U = m.MedicalRecordsUploader
log_path = os.path.join(tempfile.mkdtemp(prefix="whatsnew_"), "CHANGELOG.md")
def write(*heads):
    with open(log_path, "w", encoding="utf-8") as fh:
        fh.write("# Changelog\n\n" + "".join(f"## {h}\n2026-12-17\n\n- detail\n\n" for h in heads))

def make(seen=None):
    u = U.__new__(U)
    u.logs = []; u.log = u.logs.append
    u._settings = {} if seen is None else {"changelog_seen": seen}
    return u

write("Gamma", "Tests: a new test", "Beta", "Alpha")
u = make()
check("first start: nothing listed, the newest entry is remembered",
      u._whats_new(log_path) == ([], "Gamma"))
u = make("Alpha")
check("entries since the last one seen, newest first, without Tests:/Code: ones",
      u._whats_new(log_path) == (["Gamma", "Beta"], "Gamma"))
u = make("Gamma")
check("nothing new: nothing listed", u._whats_new(log_path) == ([], "Gamma"))
u = make("A heading since renamed")
check("last one seen is gone: nothing listed (no flood of old entries)", u._whats_new(log_path) == ([], "Gamma"))

# In the log at start-up, at most 8 lines, and the newest is remembered.
write(*[f"Change {i}" for i in range(12, 0, -1)])
u = make("Change 1")
u._whats_new = lambda: U._whats_new(u, log_path)
u.show_startup_instructions()
text = "\n".join(u.logs)
check("start-up log: heading with the count, 8 entries, then '… and 3 more'",
      "What's new since you last opened the program (11):" in text
      and "  • Change 12" in text and "  • Change 5" in text and "  • Change 4" not in text
      and "… and 3 more" in text)
check("…and the newest is remembered for next time", u._settings["changelog_seen"] == "Change 12")

# The real changelog parses, and its newest entry is read.
u = make()
got = u._whats_new()
check(f"real CHANGELOG.md: newest entry read ({got[1][:50]!r})", got[0] == [] and got[1])
print("\nALL PASS" if ok else "\nSOME FAILED")
