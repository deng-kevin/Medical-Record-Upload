"""At startup: the last folder is reopened, unless it is all uploaded (or gone)
and a newer folder beside it has scans not uploaded yet (each day's scans arrive
as a new folder beside the last one)."""
import os, sys, time, types, tempfile, importlib.util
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

root = tempfile.mkdtemp(prefix="days_")
def day(name, n, age_days):
    d = os.path.join(root, name); os.makedirs(d)
    t = time.time() - age_days * 86400
    for i in range(n):
        p = os.path.join(d, f"scan_{i:02d}.pdf"); open(p, "wb").close(); os.utime(p, (t, t))
    return d
# Each day's scans: a folder named like the others but for its digits (as "Scan 0501").
older, monday, tuesday, wednesday = (day("Scan 1201", 3, 9), day("Scan 1207", 3, 3),
                                     day("Scan 1208", 3, 2), day("Scan 1209", 6, 1))
unrelated = day("Certificates", 2, 0)        # newest of all, but not a scan folder
os.makedirs(os.path.join(root, "empty"))
all_of = lambda d: {os.path.join(d, f) for f in os.listdir(d)}

def make(mode="Pathology", done=()):
    u = U.__new__(U)
    u.mode = types.SimpleNamespace(get=lambda: mode)
    u._processed_files = set().union(*[all_of(d) for d in done]) if done else set()
    return u

u = make()
check("last folder not finished: reopened", u._pick_start_folder(monday) == (monday, ""))
u = make(done=[monday])
pick, why = u._pick_start_folder(monday)
check("last folder all uploaded: the NEWEST newer folder with scans left is opened",
      pick == wednesday and "all uploaded" in why and "Scan 1209" in why)
check("…a newer folder with another name (Certificates) is never opened",
      pick != unrelated)
u = make(done=[monday, wednesday])
check("…skipping a newer folder that is also all uploaded", u._pick_start_folder(monday)[0] == tuesday)
u = make(done=[monday, tuesday, wednesday])
check("everything newer is uploaded too: the last folder stays", u._pick_start_folder(monday) == (monday, ""))
u = make(done=[wednesday])
check("never goes back to an older folder", u._pick_start_folder(wednesday) == (wednesday, ""))
u = make()
gone = os.path.join(root, "Scan 1130")
pick, why = u._pick_start_folder(gone)
check("last folder gone: the newest folder beside it", pick == wednesday and "no longer there" in why)
check("nothing saved yet: nothing opened", u._pick_start_folder("") == ("", ""))
check("saved folder and its parent gone: nothing opened",
      u._pick_start_folder(r"C:\nowhere\at\all") == ("", ""))
u = make(mode="Records", done=[])
u._processed_files = {os.path.join(wednesday, "scan_00.pdf")}
check("Records: a folder is done when every facesheet (1st of 3) is uploaded, not yet here",
      not u._folder_done(wednesday))
u._processed_files |= {os.path.join(wednesday, "scan_03.pdf")}
check("Records: both facesheets uploaded -> done", u._folder_done(wednesday))
check("an empty folder is never 'done' and never opened",
      not make()._folder_done(os.path.join(root, "empty")))
print("\nALL PASS" if ok else "\nSOME FAILED")
