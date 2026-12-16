"""Checks for the processed-history fix. Args: <uploader.py> <temp dir>"""
import os, importlib.util, sys, os, json, glob
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")

# Prove the app no longer needs webdriver_manager: make importing it fail.
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.startswith("webdriver_manager"):
            raise ImportError("blocked for test")
sys.meta_path.insert(0, Block())

spec = importlib.util.spec_from_file_location("uploader", SCRIPT)
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
import tempfile
tmp = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp()

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

check("imports without webdriver_manager", True)
check("profile dir built from LOCALAPPDATA",
      mod.CHROME_PROFILE_DIR == os.path.join(os.environ["LOCALAPPDATA"], "Google", "Chrome", "SeleniumProfile"))

class Var:
    def get(self): return "Records"
def make(path):
    u = mod.MedicalRecordsUploader.__new__(mod.MedicalRecordsUploader)
    u._processed_path = path; u.mode = Var(); u.logs = []; u.log = u.logs.append
    u._processed_files = u._load_processed_files()
    return u

p = os.path.join(tmp, "processed_files.json")
for f in glob.glob(p + "*"): os.remove(f)

u = make(p)
check("missing file = normal first run, no warning", u._processed_files == set() and u._processed_load_error is None)
u._mark_processed(r"C:\scans\a.pdf"); u._mark_processed(r"C:\scans\b.pdf"); u._mark_processed(r"C:\scans\a.pdf")
data = json.load(open(p, encoding="utf-8"))
check("writes entries, no duplicates", [e["filename"] for e in data] == ["a.pdf", "b.pdf"])
check("no .tmp left behind", not os.path.exists(p + ".tmp"))

u2 = make(p)
check("reload keeps both files", u2._processed_files == {r"C:\scans\a.pdf", r"C:\scans\b.pdf"})

# Old-format entries (filename only) still load
json.dump([{"filename": "old.pdf"}], open(p, "w", encoding="utf-8"))
check("old filename-only entries still load", make(p)._processed_files == {"old.pdf"})

# Simulate a crash mid-write: truncated JSON
json.dump([{"filepath": r"C:\scans\a.pdf"}, {"filepath": r"C:\scans\b.pdf"}], open(p, "w", encoding="utf-8"))
raw = open(p, encoding="utf-8").read()
open(p, "w", encoding="utf-8").write(raw[: len(raw) // 2])
u3 = make(p)
backups = glob.glob(p + ".unreadable-*")
check("corrupt file -> warning set (not silent)", u3._processed_load_error and "NOT be skipped" in u3._processed_load_error)
check("corrupt file copied aside for recovery", len(backups) == 1 and open(backups[0], encoding="utf-8").read() == raw[: len(raw) // 2])

# Simulate failure DURING an atomic write: the old complete file must survive
json.dump([{"filepath": r"C:\scans\a.pdf"}], open(p, "w", encoding="utf-8"))
u4 = make(p)
boxes = []
u4._ui = lambda f, *a, **k: boxes.append(a)
real_dump = mod.json.dump
def boom(*a, **k): raise OSError("disk full (simulated)")
mod.json.dump = boom
u4._mark_processed(r"C:\scans\c.pdf")
u4._mark_processed(r"C:\scans\d.pdf")
mod.json.dump = real_dump
check("failed write keeps previous complete file", json.load(open(p, encoding="utf-8")) == [{"filepath": r"C:\scans\a.pdf"}])
check("failed write is logged, not silent", any("Could not save" in m for m in u4.logs))
check("failed write: one warning box, not one per patient", len(boxes) == 1 and "not saved" in boxes[0][0])
check("the session still knows both uploads", {r"C:\scans\c.pdf", r"C:\scans\d.pdf"} <= u4._processed_files)
u4._mark_processed(r"C:\scans\e.pdf")
saved = [e.get("filepath") for e in json.load(open(p, encoding="utf-8"))]
check("once saving works again, every upload of the session is saved",
      saved == [r"C:\scans\a.pdf", r"C:\scans\c.pdf", r"C:\scans\d.pdf", r"C:\scans\e.pdf"]
      and any("saved again" in m for m in u4.logs))


# Clear History keeps a copy (a mistaken clear can be undone), at most 3 copies
import time as _t
d = tempfile.mkdtemp(); hp = os.path.join(d, "processed_files.json")
u = make(hp); u._mark_processed(r"C:\scans\x.pdf")
kept = u.clear_processed_history()
check("Clear History: history forgotten, the file kept aside as a dated copy",
      u._processed_files == set() and not os.path.exists(hp) and kept and os.path.isfile(kept)
      and [e["filepath"] for e in json.load(open(kept, encoding="utf-8"))] == [r"C:\scans\x.pdf"])
check("…and a new session starts empty", make(hp)._processed_files == set())
for i in range(4):
    open(hp + f".cleared-2099010{i}_000000", "w").write("[]")
u = make(hp); u._mark_processed(r"C:\scans\y.pdf"); u.clear_processed_history()
check("only the 3 newest copies are kept", len(glob.glob(hp + ".cleared-*")) == 3)
u = make(hp)
check("nothing to clear: no copy made, no error", u.clear_processed_history() == "")
u._mark_processed(r"C:\scans\z.pdf")
real_replace = os.replace
def locked(a, b):
    if a == hp: raise PermissionError("in use")
    return real_replace(a, b)
os.replace = locked
r = u.clear_processed_history()
os.replace = real_replace
check("file can't be renamed: emptied instead (still cleared)",
      r == "" and make(hp)._processed_files == set())
mod_os_replace = os.replace
os.replace = lambda a, b: (_ for _ in ()).throw(PermissionError("in use"))
u = make(hp); u._processed_entries = [{"filepath": "q"}]; u._processed_files = {"q"}
open(hp, "w").write(json.dumps(u._processed_entries))
r = u.clear_processed_history()
os.replace = mod_os_replace
check("can't be cleared at all: says so (None), history kept in memory",
      r is None and u._processed_files == {"q"} and any("Could not clear" in m for m in u.logs))
print("\nALL PASS" if ok else "\nSOME FAILED")
