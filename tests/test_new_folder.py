"""Left open overnight: when the open folder is all uploaded and a NEW scan folder
appears beside it, the program opens the new one (as it does at startup).
A folder that was already there never takes over. Made-up folders and files."""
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
class Root:
    grab = None
    def grab_current(s): return s.grab
def make_folder(parent, name, n=3, age=0):
    d = os.path.join(parent, name); os.makedirs(d)
    for i in range(n):
        p = os.path.join(d, f"scan_{i:02d}.pdf"); open(p, "wb").write(b"%PDF")
        t = time.time() - age; os.utime(p, (t, t))
    return d

parent = tempfile.mkdtemp(prefix="scans_")
old_done = make_folder(parent, "Scan 1215", age=86400 * 2)
today = make_folder(parent, "Scan 1216", age=3600)
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
u.logs = []; u.log = u.logs.append
u.root = Root(); u.mode = Var("Records"); u._settings = {}
opened = []
u._select_batch_folder = lambda f, announce=True: (opened.append(f), setattr(u, "batch_folder", f),
                                                   setattr(u, "_siblings_seen", u._sibling_names(f)))
u._save_settings = lambda: None
u._processed_files = {os.path.join(today, "scan_00.pdf")}

u.batch_folder = today; u._siblings_seen = u._sibling_names(today)
check("folder all uploaded, nothing new: stays", u._switch_to_new_folder() is None and not opened)

u.batch_folder = old_done; u._siblings_seen = u._sibling_names(old_done)
u._processed_files.add(os.path.join(old_done, "scan_00.pdf"))
u._processed_files.discard(os.path.join(today, "scan_00.pdf"))     # the newer one has scans to do
check("browsed back to an older finished folder (a newer one with scans was already there): "
      "never switched away from it", u._switch_to_new_folder() is None and not opened)
check("…though at startup that newer folder would be picked (so the test means something)",
      u._pick_start_folder(old_done)[0] == today)
u._processed_files.add(os.path.join(today, "scan_00.pdf"))

u.batch_folder = today; u._siblings_seen = u._sibling_names(today)
tomorrow = make_folder(parent, "Scan 1217")
u._run_active = True
check("a new folder appears during a run: waits", u._switch_to_new_folder() is None and not opened)
u._run_active = False
u.root.grab = object()
check("…or while a question box is open: waits", u._switch_to_new_folder() is None and not opened)
u.root.grab = None
r = u._switch_to_new_folder()
check("idle, folder done, a new folder with scans: opened, and the log says why",
      r == tomorrow and opened == [tomorrow] and any("New scans:" in l and "Scan 1217" in l for l in u.logs))
check("…and once there, it stays", u._switch_to_new_folder() is None and opened == [tomorrow])

u.batch_folder = today; u._siblings_seen = u._sibling_names(today) - {"Scan 1217"}
u._processed_files.discard(os.path.join(today, "scan_00.pdf"))
check("open folder not finished: never switched", u._switch_to_new_folder() is None and opened == [tomorrow])
print("\nALL PASS" if ok else "\nSOME FAILED")
