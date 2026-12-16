"""The window always opens where it can be seen: a position saved on a monitor
that is no longer connected is dropped, a maximized window opens maximized, and
a minimized or maximized window never saves the full-screen size as normal."""
import os, sys, json, tempfile, tkinter as tk, importlib.util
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

g = U._checked_geometry
check("a position on the main screen is kept", g("634x840+100+13") == "634x840+100+13")
check("a position far off every monitor is dropped (size kept)", g("634x840+9000+5000") == "634x840")
check("negative off-screen position is dropped", g("634x840+-9000+-9000") == "634x840")
check("a tiny saved size is made usable", g("1x1+100+100") == "600x450+100+100")
check("size only is fine", g("800x600") == "800x600")
check("nonsense: the default", g("abc") == "950x750" and g(None) == "950x750")

root = tk.Tk(); root.withdraw()
u = U.__new__(U)
u.root = root
u._settings = {"geometry": "700x500+120+80"}
u._config_path = os.path.join(tempfile.mkdtemp(), "window_config.json")
u.mode = tk.StringVar(root, "Records"); u.auto_close_case = tk.BooleanVar(root, False)
u.pause_between = tk.IntVar(root, 0); u.batch_folder = ""
u.url_entry = tk.Entry(root); u.tesseract_entry = tk.Entry(root); u._settings_visible = False
root.deiconify(); u._restore_window_geometry(); root.update()
check("restored at the saved place", root.winfo_geometry() == "700x500+120+80")
root.state("zoomed"); root.update()
u._save_settings()
saved = json.load(open(u._config_path, encoding="utf-8"))
check("maximized: the normal size is kept, and 'maximized' saved",
      saved["geometry"] == "700x500+120+80" and saved["maximized"] is True)
root.state("normal"); root.update()
root.iconify(); root.update()
u._save_settings()
saved = json.load(open(u._config_path, encoding="utf-8"))
check("minimized: the normal size is kept, 'maximized' unchanged",
      saved["geometry"] == "700x500+120+80" and saved["maximized"] is True)
root.deiconify(); root.update()
u._settings["maximized"] = True
u._restore_window_geometry(); root.update()
check("saved as maximized: opens maximized", root.state() == "zoomed")
root.destroy()
print("\nALL PASS" if ok else "\nSOME FAILED")
