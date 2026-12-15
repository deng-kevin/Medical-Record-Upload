"""All runtime files live in app/data/; files from the old layout are moved once, never overwritten."""
import os, sys, tempfile, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

check("data folder is app/data", os.path.normcase(m.DATA_DIR) == os.path.normcase(os.path.join(m.APP_DIR, "data")))

# Old layout: files and folders next to the script
app = tempfile.mkdtemp(prefix="datamove_"); data = os.path.join(app, "data")
def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w", encoding="utf-8").write(text)
write(os.path.join(app, "processed_files.json"), '[{"filepath": "x.pdf"}]')
write(os.path.join(app, "window_config.json"), "{}")
write(os.path.join(app, "session_data.txt"), "s")
write(os.path.join(app, "ocr_debug.txt"), "o")
write(os.path.join(app, "logs", "upload_log_1.txt"), "log")
write(os.path.join(app, "ocr_replay", "a.json"), "{}")
write(os.path.join(app, "medical_records_uploader.py"), "# program file stays")
notes = m._move_old_data(app, data)
moved = all(os.path.exists(os.path.join(data, n)) and not os.path.exists(os.path.join(app, n)) for n in m._DATA_ITEMS)
check("old files and folders are moved into data/", moved and len(notes) == 6)
check("history content kept", open(os.path.join(data, "processed_files.json"), encoding="utf-8").read() == '[{"filepath": "x.pdf"}]')
check("folder contents kept (logs, ocr_replay)", os.path.exists(os.path.join(data, "logs", "upload_log_1.txt"))
      and os.path.exists(os.path.join(data, "ocr_replay", "a.json")))
check("program files are not moved", os.path.exists(os.path.join(app, "medical_records_uploader.py")))
check("second start: nothing to move, no notes", m._move_old_data(app, data) == [])

# Both places have a file: data wins, nothing overwritten
write(os.path.join(app, "processed_files.json"), "OLD")
notes = m._move_old_data(app, data)
check("file in both places -> data copy kept, old one left, noted",
      open(os.path.join(data, "processed_files.json"), encoding="utf-8").read() != "OLD"
      and os.path.exists(os.path.join(app, "processed_files.json")) and any("both" in n for n in notes))
os.remove(os.path.join(app, "processed_files.json"))

# Old logs folder reappears with a new file and one that already exists
write(os.path.join(app, "logs", "upload_log_2.txt"), "new")
write(os.path.join(app, "logs", "upload_log_1.txt"), "DIFFERENT")
m._move_old_data(app, data)
check("folder in both places -> new files moved in, existing ones not overwritten",
      os.path.exists(os.path.join(data, "logs", "upload_log_2.txt"))
      and open(os.path.join(data, "logs", "upload_log_1.txt"), encoding="utf-8").read() == "log")
print("\nALL PASS" if ok else "\nSOME FAILED")
