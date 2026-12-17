"""Fixes from a review of settings.py: the upload history, the unclosed-cases list,
the folder watch and the settings file. Made-up values in temp folders only.
Run: python test_settings_review.py <path to medical_records_uploader.py>"""
import os, sys, json, tempfile, importlib.util, builtins
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
S = sys.modules["uploader.settings"]
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

def make():
    u = U.__new__(U); u.logs = []; u.log = u.logs.append
    u._data_dir = tempfile.mkdtemp(prefix="setrev_")
    u._ui = lambda *a, **k: None
    return u

# 1. Clear History that fails completely keeps the history in memory.
u = make()
u._processed_path = os.path.join(u._data_dir, "processed_files.json")
u._processed_entries = [{"filepath": "C:/x/a_001.pdf"}, {"filepath": "C:/x/a_004.pdf"}]
u._processed_files = {"C:/x/a_001.pdf", "C:/x/a_004.pdf"}
json.dump(u._processed_entries, open(u._processed_path, "w"))
real_replace = S.os.replace
def no_replace(a, b): raise PermissionError("in use")
S.os.replace = no_replace
try:
    r = u.clear_processed_history()
finally:
    S.os.replace = real_replace
check("Clear History that can't rename or rewrite the file: None, nothing forgotten in memory",
      r is None and len(u._processed_entries) == 2)

# 2. The unclosed-cases list: a file locked for a moment is never treated as broken.
u = make()
path = u._unclosed_path()
json.dump([{"mrn": "70001", "date": "11/18/2025", "file": "a", "reason": "r", "when": "w"},
           {"mrn": "70002", "date": "11/19/2025", "file": "b", "reason": "r", "when": "w"}], open(path, "w"))
real_open = builtins.open
locked = {"n": 99}
def open_locked(p, *a, **k):
    if os.path.abspath(str(p)) == os.path.abspath(path) and locked["n"] > 0:
        locked["n"] -= 1
        raise PermissionError("being scanned")
    return real_open(p, *a, **k)
builtins.open = open_locked
try:
    u._note_unclosed("70003", "11/20/2025", "C:/x/c.pdf", "reason")
finally:
    builtins.open = real_open
on_disk = json.load(open(path))
check("locked the whole time: the list isn't overwritten with only the new case, nor moved aside",
      [e["mrn"] for e in on_disk] == ["70001", "70002"]
      and not [f for f in os.listdir(u._data_dir) if "unreadable" in f]
      and any("not added" in l for l in u.logs))
locked["n"] = 2                                  # locked for a moment only
builtins.open = open_locked
try:
    u._note_unclosed("70003", "11/20/2025", "C:/x/c.pdf", "reason")
finally:
    builtins.open = real_open
check("locked for a moment: read again, and the new case is added to the others",
      [e["mrn"] for e in json.load(open(path))] == ["70001", "70002", "70003"])
open(path, "w").write("{not json")
check("a file that really is broken is still kept aside and a new list started",
      u._load_unclosed() == [] and [f for f in os.listdir(u._data_dir) if "unreadable" in f])

# 3. The folder watch: one unreadable look doesn't hide the scans added meanwhile.
u = make()
folder = tempfile.mkdtemp(prefix="setrev_scans_")
for n in ("s_001.pdf", "s_002.pdf", "s_003.pdf"):
    open(os.path.join(folder, n), "wb").write(b"%PDF")
u.batch_folder = folder
u.check_files_complete = False
u._update_files_label = lambda: None
u._schedule_preread = lambda: u.logs.append("preread")
u._notice_folder_changes()                     # first look: remembered
sig_ok = u._folder_signature
u._folder_signature = lambda f: None           # the drive drops for a moment
u._notice_folder_changes()
u._folder_signature = sig_ok
for n in ("s_004.pdf", "s_005.pdf", "s_006.pdf"):
    open(os.path.join(folder, n), "wb").write(b"%PDF")
seen = u._notice_folder_changes()
check("scans added while the folder couldn't be read are still noticed", seen and "preread" in u.logs)

# 4. A settings file that can't be saved is said once.
u = make()
u._config_path = os.path.join(u._data_dir, "no_such_dir", "window_config.json")
u._settings = {}
for _ in range(3):
    try:
        u._save_settings()
    except Exception:
        pass
check(f"settings that can't be saved: said once in the log ({sum('could not be saved' in l for l in u.logs)})",
      sum("could not be saved" in l for l in u.logs) == 1)

# 5. Run time learned from runs, for the estimate after Check Files.
u = make(); u._settings = {}; saves = []
u._ui = lambda fn, *a, **k: saves.append(fn)
check("no runs yet: no estimate", u._learned_secs("Records") is None)
u._learn_secs("Records", 40.0, 1)
check("one patient is too few to learn from", u._learned_secs("Records") is None)
u._learn_secs("Records", 40.0, 5)
check("first run: its own time per patient, and saved", u._learned_secs("Records") == 40.0 and saves)
u._learn_secs("Records", 60.0, 5)
check("next run counts most (60 after 40 → 52)", u._learned_secs("Records") == 52.0)
u._learn_secs("Records", 99999.0, 5)
check("a clock jump is ignored", u._learned_secs("Records") == 52.0)
check("each mode learns its own", u._learned_secs("Pathology") is None)
u._settings["secs_per_item"] = "broken"
check("a broken saved value is ignored", u._learned_secs("Records") is None)
u._learn_secs("Records", 30.0, 3)
check("…and replaced by the next run", u._learned_secs("Records") == 30.0)
dw = U._duration_words
check("durations in words", (dw(20), dw(90), dw(600), dw(3900)) ==
      ("under a minute", "2 min", "10 min", "1 h 5 min"))

print("\nALL PASS" if ok else "\nSOME FAILED")
