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

# Scans added to the open folder while the program waits
w = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
w.logs = []; w.log = w.logs.append
work = make_folder(tempfile.mkdtemp(prefix="scans2_"), "Scan 1218")
w.batch_folder = work; w._folder_sig = w._folder_signature(work)
calls = []
w._update_files_label = lambda: calls.append("label")
w._schedule_preread = lambda: calls.append("read")
w.check_files_complete = True
class Label:
    def __init__(s): s.text = "✓ 1/1 MRNs ready"
    def cget(s, k): return s.text
    def config(s, **k): s.text = k.get("text", s.text)
w.check_status_label = Label()
check("nothing changed: nothing done", w._notice_folder_changes() is False and not calls)
open(os.path.join(work, "scan_03.pdf"), "wb").write(b"%PDF")
w._run_active = True
check("scans added during a run: left for later", w._notice_folder_changes() is False and not calls)
w._run_active = False
check("idle: the count is updated and the new scans are read",
      w._notice_folder_changes() is True and calls == ["label", "read"])
check("…and after Check Files the log says they weren't checked",
      any("1 file(s)" in l and "Check Files again" in l for l in w.logs))
check("…only once", w._notice_folder_changes() is False)
# The count is everything added since Check Files, not since the last minute's look,
# and in Records it says how many patients that is (3 scans each).
w._names_at_check = {"scan_00.pdf", "scan_01.pdf", "scan_02.pdf"}
w.logs.clear()
for i in (4, 5):
    open(os.path.join(work, f"scan_{i:02d}.pdf"), "wb").write(b"%PDF")
w._notice_folder_changes()
check("more scans later: no new log line (one per Check Files), the count goes beside Check Files",
      not w.logs and w.check_status_label.text == "✓ 1/1 MRNs ready  ·  3 new since")
open(os.path.join(work, "scan_06.pdf"), "wb").write(b"%PDF"); w.logs.clear()
w._notice_folder_changes()
check("…counted since Check Files, not since the last look: 4 new",
      not w.logs and w.check_status_label.text == "✓ 1/1 MRNs ready  ·  4 new since")
w2 = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
w2.logs = []; w2.log = w2.logs.append
w2.batch_folder = work; w2._folder_sig = w2._folder_signature(work)
w2._update_files_label = w2._schedule_preread = lambda: None
w2.check_files_complete = True; w2._names_at_check = {"scan_00.pdf", "scan_01.pdf", "scan_02.pdf"}
open(os.path.join(work, "scan_07.pdf"), "wb").write(b"%PDF"); open(os.path.join(work, "scan_08.pdf"), "wb").write(b"%PDF")
w2._notice_folder_changes()
check("the one log line counts patients in Records (6 scans = 2) …",
      any("since Check Files: 6 file(s), 2 patient(s)" in l for l in w2.logs))
w3 = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
w3.logs = []; w3.log = w3.logs.append
w3.batch_folder = work; w3._folder_sig = w3._folder_signature(work)
w3._update_files_label = w3._schedule_preread = lambda: None
w3.check_files_complete = True
w3._names_at_check = {f"scan_{i:02d}.pdf" for i in range(5)}      # 10 scans now: 5 new
open(os.path.join(work, "scan_09.pdf"), "wb").write(b"%PDF")
w3._notice_folder_changes()
check("…and says when a patient may still be scanning (5 new: not a multiple of 3)",
      any("5 file(s)" in l and "still be scanning" in l for l in w3.logs))
open(os.path.join(work, "scan_03.pdf"), "ab").write(b"more pages")
calls.clear(); w.check_files_complete = False
check("a scan still being written (it grew): read again", w._notice_folder_changes() is True and calls == ["label", "read"])
print("\nALL PASS" if ok else "\nSOME FAILED")
