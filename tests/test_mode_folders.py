"""Each mode keeps its own folder: Records scans and Pathology reports usually live
in different folders. Switching mode opens that mode's folder (unless a folder
picked with Browse hasn't been used yet), Check Files makes a folder its mode's,
and the new-day jump at startup only moves to a folder named like the last one
(digits aside), never to the other mode's folder or an unrelated one.
Made-up folders and empty files."""
import os, sys, tempfile, time, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

class Var:
    def __init__(s, v): s.v = v
    def get(s): return s.v
    def set(s, v): s.v = v

def make_folder(parent, name, n=3, age=0):
    d = os.path.join(parent, name); os.makedirs(d)
    for i in range(n):
        p = os.path.join(d, f"scan_{i:02d}.pdf"); open(p, "wb").write(b"%PDF")
        t = time.time() - age; os.utime(p, (t, t))
    return d

parent = tempfile.mkdtemp(prefix="scans_")
rec = make_folder(parent, "Scan 0501", n=3, age=7200)
path = make_folder(parent, "Scan PATH", n=2, age=7200)
certs = make_folder(parent, "Certificates", n=4, age=0)          # newest of all, unrelated

def make(settings):
    u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
    u.logs = []; u.log = u.logs.append
    u._settings = settings
    u.mode = Var(settings.get("mode", "Records"))
    u._processed_files = set()
    u.batch_folder = ""
    u.opened, u.saves = [], []
    u._select_batch_folder = lambda f, announce=True: (u.opened.append(f), setattr(u, "batch_folder", f))
    u._save_settings = lambda: u.saves.append(dict(u._settings.get("mode_folders") or {}))
    u._ui = lambda f, *a, **k: f(*a, **k)
    return u

# Settings saved before there was one folder per mode: the one folder counts for its mode.
u = make({"mode": "Pathology", "batch_folder": path})
check("old settings: the saved folder is the saved mode's folder",
      u._mode_folders() == {"Pathology": path})

u.batch_folder = path
u.mode.set("Records")
check("no Records folder known yet: switching to Records leaves the folder alone",
      u._folder_for_mode() is None and u.batch_folder == path)

# Check Files in Records on the Records folder makes it Records' folder (and saves it).
u.batch_folder = rec
u._remember_mode_folder("Records", rec)
check("Check Files makes a folder its mode's folder, and it is saved",
      u._mode_folders() == {"Records": rec, "Pathology": path} and u.saves[-1] == {"Records": rec, "Pathology": path})

u.mode.set("Pathology")
check("switching to Pathology opens the Pathology folder, and the log says so",
      u._folder_for_mode() == path and u.batch_folder == path
      and any("Pathology folder opened" in l for l in u.logs))
u.mode.set("Records")
check("…and back to Records opens the Records folder", u._folder_for_mode() == rec and u.batch_folder == rec)
check("…switching to the mode whose folder is already open does nothing", u._folder_for_mode() is None)

# A folder picked with Browse stays on mode switches until Check Files uses it.
other = make_folder(parent, "Elsewhere", n=1)
u._browsed = True; u.batch_folder = other
u.mode.set("Pathology")
check("a folder you picked with Browse stays when you switch mode",
      u._folder_for_mode() is None and u.batch_folder == other)
u._remember_mode_folder("Pathology", other)
u.mode.set("Records")
check("…once Check Files has used it (now Pathology's folder), switching to Records opens Records'",
      u._folder_for_mode() == rec and u._mode_folders()["Pathology"] == other)

# Never while busy, and not while the saved settings are being restored.
u.mode.set("Pathology")
for flag in ("_run_active", "_checking", "processing", "_restoring_settings"):
    setattr(u, flag, True)
    check(f"no folder change while {flag}", u._folder_for_mode() is None and u.batch_folder == rec)
    setattr(u, flag, False)

# The new-day jump: only to a folder named like the last one, never the other mode's.
u = make({"mode": "Records", "mode_folders": {"Records": rec, "Pathology": path}})
u._processed_files = {os.path.join(rec, "scan_00.pdf")}            # the Records folder is done
check("Records folder done, only unrelated folders have newer scans: it stays "
      "(Certificates and Scan PATH are never picked)",
      u._pick_start_folder(rec, avoid=[path])[0] == rec)
nextday = make_folder(parent, "Scan 0502", n=3, age=0)
pick, why = u._pick_start_folder(rec, avoid=[path])
check("…a new day's folder named like it (Scan 0502) is picked, with the reason",
      pick == nextday and "Scan 0502" in why)
u.mode.set("Pathology")
u._processed_files = {os.path.join(path, f) for f in ("scan_00.pdf", "scan_01.pdf")}   # PATH done
check("Pathology folder done: it stays, never jumping to the Records folders",
      u._pick_start_folder(path, avoid=[rec])[0] == path)
# The other mode's folder is never picked, even when named like this one.
u.mode.set("Records")
u._processed_files = {os.path.join(rec, "scan_00.pdf"), os.path.join(nextday, "scan_00.pdf")}
twin = make_folder(parent, "Scan 0600", n=1, age=0)
check("a folder named like Records' but remembered as Pathology's is never picked",
      u._pick_start_folder(rec, avoid=[twin])[0] != twin)
print("\nALL PASS" if ok else "\nSOME FAILED")
