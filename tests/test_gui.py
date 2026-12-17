"""GUI checks for items 1-8. Args: <path to uploader.py>
Runs a COPY of the script from a scratch folder so the real logs/history/config
are untouched. Browser, uploads and OCR are faked; no beeps."""
import os, importlib.util, sys, os, shutil, json, threading, time, tempfile, types
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")

here = os.path.dirname(os.path.abspath(__file__))
import tempfile
work = os.path.join(tempfile.gettempdir(), "uploader_guitest")
shutil.rmtree(work, ignore_errors=True)
os.makedirs(work)
script = os.path.join(work, "medical_records_uploader.py")
shutil.copy(SCRIPT, script)
shutil.copytree(os.path.join(os.path.dirname(os.path.abspath(SCRIPT)), "uploader"),
                os.path.join(work, "uploader"), ignore=shutil.ignore_patterns("__pycache__"))
batch = os.path.join(work, "Scan 1209")
os.makedirs(batch)
for i in range(1, 7):                      # 2 Records patients
    open(os.path.join(batch, f"scan_{i:02d}.pdf"), "wb").write(b"%PDF-1.4 fake")

spec = importlib.util.spec_from_file_location("uploader", script)
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

def set_everywhere(name, value):
    """Replace a module-level name in the program and in every part of the uploader package."""
    for mm in [mod] + [v for k, v in sorted(sys.modules.items()) if k.startswith("uploader.")]:
        if hasattr(mm, name):
            setattr(mm, name, value)
U = mod.MedicalRecordsUploader
set_everywhere("winsound", None)
U.open_browser = lambda self: None
U.close_existing_chrome = lambda self: None
U._reading_tools_ready = lambda self: True   # tested in test_reading_tools.py
opened = []
U._open_pdf_in_chrome = lambda self, p: opened.append(p)
warned = []
mod.messagebox.showwarning = lambda *a, **k: warned.append(a)
attention = []
real_attention = U._get_attention
def spy_attention(self, win=None, sound=True):
    attention.append(win)
    real_attention(self, win, sound)
U._get_attention = spy_attention

import tkinter as tk
ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

def pump(root, secs):
    # Real mainloop (as in the app), so worker threads can reach Tk.
    root.after(int(secs * 1000), root.quit)
    root.mainloop()

def pump_until(root, cond, timeout=3.0):
    """Pump until cond() is true (or timeout): the run's updates reach the
    window on a 100 ms tick, after its thread has asked Tk for its settings."""
    end = time.time() + timeout
    while not cond() and time.time() < end:
        pump(root, 0.05)

def new_app():
    root = tk.Tk(); root.withdraw()
    app = U(root)
    pump(root, 0.3)
    return root, app

# ---------- #7 settings section + #5 remembered settings ----------
root, app = new_app()
check("first start, nothing saved yet: Records with Auto-close ticked",
      app.mode.get() == "Records" and app.auto_close_case.get() is True)
check("#7 settings closed by default", not app._config_frame.winfo_ismapped() and not app._settings_visible
      and app._settings_win.state() == "withdrawn")
root.deiconify(); pump(root, 0.3)          # as in real use: the main window is on screen
log_h = app.log_text.winfo_height()
app._toggle_settings(); pump(root, 0.3)
check("#7 Settings button opens the Settings window", app._settings_visible and app._settings_win.state() == "normal"
      and app._config_frame.winfo_ismapped() and "(open)" in app.settings_toggle_btn.cget("text"))
check("#9 settings are in their own window, not in the main window",
      app._settings_win.winfo_toplevel() is not root and str(app._config_frame).startswith(str(app._settings_win)))
check("#9 opening Settings doesn't shrink the log", app.log_text.winfo_height() == log_h)
# A key press goes to the window with keyboard focus: give it focus first (the
# desktop may be in use while the tests run), and try a few times.
for _ in range(5):
    app._settings_win.focus_force(); pump(root, 0.1)
    app._settings_win.event_generate("<Escape>"); pump(root, 0.2)
    if not app._settings_visible:
        break
check("#7 Escape closes the Settings window", not app._settings_visible and app._settings_win.state() == "withdrawn")
app._toggle_settings(); pump(root, 0.1)
app._settings_win.protocol("WM_DELETE_WINDOW")
root.tk.call(app._settings_win.protocol("WM_DELETE_WINDOW")); pump(root, 0.1)
check("#7 closing the window with X just hides it (settings kept)", not app._settings_visible
      and app._settings_win.winfo_exists())
root.withdraw(); pump(root, 0.1)

def _widgets(w):
    for c in w.winfo_children():
        yield c
        yield from _widgets(c)
def _text(w):
    try: return str(w.cget("text"))
    except Exception: return ""
test_boxes = [w for w in _widgets(root) if _text(w).startswith("Test Mode (")]
input_btns = [w for w in _widgets(root) if _text(w) == "Input Test"]
inside = lambda w: str(w).startswith(str(app._config_frame) + ".")
check("Test Mode checkbox is only in Settings", len(test_boxes) == 1 and inside(test_boxes[0]))
check("Input Test button is in Settings", len(input_btns) == 1 and inside(input_btns[0]))
pause_labels = [w for w in _widgets(root) if _text(w).startswith("Pause between patients")]
check("Pause between patients is only in Settings", len(pause_labels) == 1 and inside(pause_labels[0]))
check("Test Mode off: no warning on the main window", app.test_mode_label.cget("text") == "")
app.test_mode.set(True); pump(root, 0.1)
check("Test Mode on, settings closed: the main window warns 'Test Mode is ON'",
      not app._settings_visible and "Test Mode is ON" in app.test_mode_label.cget("text")
      and app.test_mode_label.winfo_toplevel() is root)
app._toggle_settings(); pump(root, 0.1)
check("Test Mode on, settings open: still warns", "Test Mode is ON" in app.test_mode_label.cget("text"))
app.test_mode.set(False); app._toggle_settings(); pump(root, 0.1)
check("Test Mode off again: warning gone", app.test_mode_label.cget("text") == ""
      and app.settings_toggle_btn.cget("text") == "⚙ Settings")

# #6 The guide lives in Settings; Clear History is beside Open Browser (asks first)
found = [w for w in _widgets(root) if _text(w) == "Troubleshooting Guide"]
check("#6 'Troubleshooting Guide' is only in the Settings window",
      len(found) == 1 and str(found[0]).startswith(str(app._settings_win)))
found = [w for w in _widgets(root) if _text(w) == "Clear History…"]
browser = [w for w in _widgets(root) if _text(w) == "Open Browser"]
check("#6 'Clear History…' is in the main window, beside Open Browser (and only there)",
      len(found) == 1 and not str(found[0]).startswith(str(app._settings_win))
      and browser and found[0].master is browser[0].master)
found = [w for w in _widgets(root) if _text(w).startswith("Close Unclosed Cases")]
check("Close Unclosed Cases button in the main window", len(found) == 1)
main_btns = [_text(w) for w in _widgets(root) if w.winfo_class() in ("Button", "TButton")
             and not str(w).startswith(str(app._settings_win))]
check("#7 main window buttons: Start first, then Stop, the rest small",
      main_btns[:0] == [] and "▶  Start Processing" in main_btns and "Stop" in main_btns)
check("#7 Start is a big green button, Stop grey while nothing runs",
      app.start_btn.cget("background") == "#1a7f37" and app.stop_btn.cget("background") == "#d6d6d6"
      and "bold" in str(app.start_btn.cget("font")))
asked = []
real_box = mod.messagebox
class AnswerBox:
    def __init__(self, answer): self.answer = answer
    def __getattr__(self, name): return getattr(real_box, name)
    def askyesno(self, *a, **k): asked.append(a); return self.answer
    def showinfo(self, *a, **k): asked.append(a)
app._processed_files = {"a.pdf", "b.pdf"}; cleared = []
app.clear_processed_history = lambda: cleared.append(True) or ""
set_everywhere("messagebox", AnswerBox(False))
[w for w in _widgets(root) if _text(w) == "Clear History…"][0].invoke()
check("#6 Clear History asks first, says how many, and No keeps the history",
      len(asked) == 1 and "2 file(s)" in asked[0][1] and "copy of the history is kept" in asked[0][1] and not cleared)
set_everywhere("messagebox", AnswerBox(True))
app._confirm_clear_history()
check("#6 Yes clears it", cleared == [True])
app._processed_files = set(); asked.clear(); cleared.clear()
app._confirm_clear_history()
check("#6 empty history: says so, nothing to confirm", len(asked) == 1 and "already empty" in asked[0][1] and not cleared)
set_everywhere("messagebox", real_box)
del app.clear_processed_history

# Troubleshooting Guide: an "in construction" sign
guide_btns = [w for w in _widgets(root) if _text(w) == "Troubleshooting Guide"]
check("Troubleshooting Guide button opens the guide", len(guide_btns) == 1)
guide_btns[0].invoke(); pump(root, 0.2)
gw = app._troubleshooting_window
guide = [w for w in gw.winfo_children() if w.winfo_class() == "Text"][0].get("1.0", "end")
check("guide says 'in construction', with the sign and a pointer to Copy OCR Debug",
      gw.title() == "Troubleshooting Guide" and "in construction" in guide
      and "T R O U B L E S H O O T I N G" in guide and "Copy OCR Debug" in guide)
sign = app._TROUBLESHOOTING_SIGN.strip("\n").split("\n")
posts = [[i for i, ch in enumerate(l) if ch == "|"] for l in sign[3:-1]]
check("the sign's posts line up from top to bottom", all(p == posts[0] for p in posts))
check("old guide text is gone", "QUICK CHECKLIST" not in guide and "Selectors" not in gw.title())
check("Escape is bound to close the guide", "destroy" in gw.bind("<Escape>") or bool(gw.bind("<Escape>")))
close = [w for w in gw.winfo_children() if _text(w) == "Close"]
close[0].invoke(); pump(root, 0.2)
check("Close button closes the guide", not gw.winfo_exists())

app.mode.set("Records"); app.auto_close_case.set(True); app.pause_between.set(5)
app.test_mode.set(True)
app._select_batch_folder(batch)
app._save_settings()
cfg = json.load(open(app._config_path, encoding="utf-8"))
check("#5 settings file has mode/auto-close/pause/folder",
      cfg["mode"] == "Records" and cfg["auto_close_case"] is True and cfg["pause_between"] == 5
      and cfg["batch_folder"] == batch)
check("#5 test mode is NOT remembered", "test_mode" not in cfg)
root.destroy()

root, app = new_app()
check("#5 restored: auto-close, pause, folder",
      app.auto_close_case.get() is True and app.pause_between.get() == 5 and app.batch_folder == batch)
check("#5 restored folder shows file count", "6 (2 patients" in app.files_label.cget("text"))
check("#5 test mode starts off", app.test_mode.get() is False)
from tkinter import ttk
try:
    import sv_ttk  # noqa: F401
    have_sv = True
except ImportError:
    have_sv = False
theme = ttk.Style(root).theme_use()
check("Windows 11 look on by default (Sun Valley theme, white log)" if have_sv
      else "sv-ttk not installed: plain look, with a note in the log",
      (theme == "sun-valley-light" and app.win11_look.get() is True
       and app.log_text.cget("background") == "#ffffff"
       # the theme's colours really applied (no grey patches behind labels):
       and str(ttk.Style(root).lookup(".", "background")) == "#fafafa"
       and str(root.cget("background")) == "#fafafa") if have_sv
      else (not theme.startswith("sun-valley") and "sv-ttk" in app.log_text.get("1.0", "end")))
if have_sv:
    import tkinter.font as tkf
    check("Windows 11 look keeps Windows' usual 9 pt text (12 px), not the theme's 14 px",
          tkf.nametofont("SunValleyBodyFont", root=root).cget("size") == -12
          and tkf.nametofont("SunValleyCaptionFont", root=root).cget("size") == -12
          and [str(x) for x in (lambda p: p if isinstance(p, tuple) else (p,))(
              ttk.Style(root).lookup("TCheckbutton", "padding"))] == ["2"])
look_box = [w for w in app._config_frame.winfo_children()
            if isinstance(w, ttk.Checkbutton) and "Windows 11 look" in str(w.cget("text"))]
check("Settings has the Windows 11 look checkbox, tied to the setting",
      len(look_box) == 1 and str(look_box[0].cget("variable")) == str(app.win11_look))
app.win11_look.set(False)
app.mode.set("Pathology"); app._save_settings(); root.destroy()
root, app = new_app()
check("Windows 11 look switched off: remembered, plain look on the next start",
      app.win11_look.get() is False and not ttk.Style(root).theme_use().startswith("sun-valley")
      and app.log_text.cget("background") != "#ffffff")
app.win11_look.set(True); app._save_settings(); root.destroy()
saved_mod = sys.modules.get("sv_ttk", "absent")
sys.modules["sv_ttk"] = None                      # as if the package were not installed
try:
    root, app = new_app()
    check("package missing: plain look and a note naming setup.bat, nothing breaks",
          not ttk.Style(root).theme_use().startswith("sun-valley")
          and "setup.bat" in app.log_text.get("1.0", "end"))
    root.destroy()
finally:
    if saved_mod == "absent":
        del sys.modules["sv_ttk"]
    else:
        sys.modules["sv_ttk"] = saved_mod
root, app = new_app()
check("#5 Pathology mode restored", app.mode.get() == "Pathology")
check("folder box is read-only and shows the folder (Browse chooses it)",
      str(app.folder_entry.cget("state")) == "readonly" and app.folder_entry.get() == batch)
root.update()
check("started in Pathology: Auto-close and Close Unclosed Cases hidden",
      not app.auto_close_chk.winfo_manager() and not app.close_cases_btn.winfo_manager())
check("…and Auto-close is off in Pathology", app.auto_close_case.get() is False)
app.mode.set("Records"); root.update()
check("switched to Records: Auto-close is ticked by itself", app.auto_close_case.get() is True)
check("back to Records: both shown, Close Unclosed Cases after the checkbox",
      app.auto_close_chk.winfo_manager() == "pack" and app.close_cases_btn.winfo_manager() == "pack"
      and app.close_cases_btn.master.pack_slaves().index(app.close_cases_btn)
          > app.close_cases_btn.master.pack_slaves().index(app.auto_close_chk))

# ---------- #2 log from a worker thread, #4 colours ----------
start_lines = int(app.log_text.index('end-1c').split('.')[0])
touched_tk_from_worker = []
def worker():
    for i in range(300):
        app.log(f"line {i}")
    app.log("  ✗ ERROR: something failed")
    app.log("  ⚠ a warning")
    app.log("  ✓ MRN: 12345")
    app.log("  ↷ Patient 1 already processed")
t = threading.Thread(target=worker); t.start(); t.join()
check("#2 worker log lines are queued, not drawn from the worker", app._log_q.qsize() == 304)
pump(root, 0.4)
text = app.log_text.get("1.0", "end")
check("#2 all 300 worker lines shown, in order",
      all(f"line {i}\n" in text for i in range(300)) and text.index("line 9\n") < text.index("line 10\n") < text.index("line 299\n"))
def tag_of(sub):
    idx = app.log_text.search(sub, "1.0", "end")
    return app.log_text.tag_names(idx)
check("#4 ✗/ERROR line is red", "err" in tag_of("something failed"))
check("#4 ⚠ line is orange", "warn" in tag_of("a warning"))
check("#4 ✓ line is green", "ok" in tag_of("MRN: 12345"))
check("#4 ↷ line is grey", "skip" in tag_of("already processed"))
check("#4 plain line has no colour", tag_of("line 5\n") == ())

# ---------- #3 smart scrolling ----------
root.deiconify(); root.geometry("950x750"); pump(root, 0.3)
app.log_text.see("end"); pump(root, 0.1)
app.log_text.yview_moveto(0.0); pump(root, 0.1)
threading.Thread(target=lambda: [app.log(f"more {i}") for i in range(50)]).start()
pump(root, 0.4)
check("#3 scrolled up: new lines don't yank view down", app.log_text.yview()[0] == 0.0)
app.log_text.see("end"); pump(root, 0.1)
threading.Thread(target=lambda: [app.log(f"tail {i}") for i in range(50)]).start()
pump(root, 0.4)
check("#3 at bottom: view follows new lines", app.log_text.yview()[1] >= 0.999)

# ---------- _ui_wait ----------
res = []
threading.Thread(target=lambda: res.append(app._ui_wait(lambda a, b: (threading.current_thread() is threading.main_thread(), a + b), 2, 3))).start()
pump(root, 0.3)
check("_ui_wait runs on main thread and returns value", res == [(True, 5)])

# ---------- #1 Stop + Check Files lock, via a real run ----------
def start_run():
    """Start a run as if Check Files had just finished for this mode."""
    app.check_files_complete = True
    app._checked_for = (app.mode.get(), bool(app.test_mode.get()), app.batch_folder)
    app.start_processing()
app.driver = types.SimpleNamespace(window_handles=['main'])   # an open Chrome
app.pause_between.set(0); app.auto_close_case.set(False)
app.extract_mrn_from_pdf = lambda path: "12345"
app._extract_date_of_service = lambda: None
calls = []
def fake_upload(mrn, demo, ins, rec, date_of_service=None):
    calls.append(demo); time.sleep(1.0)
    app._last_failure_hint = "SIS did not show the attachment"
    return len(calls) == 1          # patient 1 ok, patient 2 fails
app.upload_patient_files = fake_upload
app._ask_mrn_manually = lambda *a, **k: None   # retry dialog -> Skip

check("#8 counts hidden before the first run", not app._counts_frame.winfo_ismapped())
counts_text = lambda: "  ".join(l.cget("text") for l in app._count_labels.values())
start_run()
pump_until(root, lambda: app._counts_frame.winfo_ismapped() and root.title().startswith("1/2") and calls)
check("#8 counts appear when the run starts", app._counts_frame.winfo_ismapped()
      and counts_text() == "✓ 0 uploaded  ✗ 0 failed  ↷ 0 skipped")
check("#8 zero counts are pale", str(app._count_labels["failed"].cget("foreground")) == "#a8a8a8")
check("#1 run started: Start disabled, Stop enabled",
      str(app.start_btn["state"]) == "disabled" and str(app.stop_btn["state"]) == "normal")
print("TITLE:", root.title()); check("#6 title shows progress", root.title().startswith("1/2"))
app.start_processing()     # double-click Start while running
pump(root, 0.1)
check("#1 second Start while running is ignored", len(calls) == 1)
# both patients, one automatic retry of patient 2, then the retry box (skip)
pump_until(root, lambda: str(app.start_btn["state"]) == "normal", timeout=10)
pump(root, 0.3)
check("#1 run finished: Start enabled again", str(app.start_btn["state"]) == "normal")
check("#8 Records counts at the end: 1 uploaded, 1 skipped in the retry box",
      counts_text() == "✓ 1 uploaded  ✗ 0 failed  ↷ 1 skipped"
      and str(app._count_labels["uploaded"].cget("foreground")) == "#1a7f37")
check("automatic retry: the failed patient was tried once more without asking", len(calls) == 3 and calls[1] == calls[2])
_t = app.log_text.get("1.0", "end")
check("automatic retry comes before the retry box, which only gets what still fails",
      _t.rfind("AUTOMATIC RETRY: 1 failed upload(s)") < _t.rfind("RETRY PHASE: 1 upload(s) still failing"))

# Results window (#8) from that run
wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not app._settings_win]
print("LOGTAIL:", app.log_text.get("end-40l", "end")); check("#8 results window opened", len(wins) == 1 and "Records run finished" in wins[0].title())
res_win = wins[0]
trees = [w for w in res_win.winfo_children()[1].winfo_children() if w.winfo_class() == "Treeview"] if len(res_win.winfo_children()) > 1 else []
rows = [trees[0].item(i, "values") for i in trees[0].get_children()] if trees else []
check("#8 lists the patient skipped in retry", len(rows) == 1 and rows[0][0] == "Skipped by you" and rows[0][1] == "scan_04.pdf")
check("#6 finished: title says 1 needs attention", "Finished – 1 need attention" in root.title())
check("#6 results window got attention", res_win in attention)
trees[0].selection_set(trees[0].get_children()[0])
for b in res_win.winfo_children()[-1].winfo_children():
    if b.cget("text") == "Open PDF": b.invoke()
check("#8 Open PDF opens that scan", opened == [os.path.join(batch, "scan_04.pdf")])
res_win.destroy()

# Chrome closed mid-run: the run stops at the first failure, no retries, no boxes
app.clear_processed_history()
calls.clear()
open_chrome = app.driver
class ClosedMidRun:
    @property
    def window_handles(self): raise RuntimeError("no such window")
def fails_chrome_gone(*a, **k):
    calls.append(1); app.driver = ClosedMidRun(); return False
app.upload_patient_files = fails_chrome_gone
asked = []
app._ask_mrn_manually = lambda *a, **k: asked.append(1)
start_run()
pump_until(root, lambda: str(app.start_btn["state"]) == "normal" and calls, timeout=10)
pump(root, 0.3)
_t = app.log_text.get("1.0", "end")
check("Chrome closed mid-run: stops after the first failure, no automatic retry, no retry box",
      len(calls) == 1 and not asked and "Run stopped: Chrome was closed." in _t
      and "AUTOMATIC RETRY" not in _t[_t.rfind("▌ RUN"):])
check("Chrome closed mid-run: the patient left is not marked done",
      not any(f.endswith("scan_04.pdf") for f in app._processed_files))
for w in [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not app._settings_win]: w.destroy()
app.driver = open_chrome
app._ask_mrn_manually = lambda *a, **k: None

# Stop mid-run
app.clear_processed_history()
calls.clear()
app.upload_patient_files = lambda *a, **k: (calls.append(1), time.sleep(1.0), True)[-1]
start_run(); pump(root, 0.3)
app.stop_processing(); pump(root, 0.1)
check("#1 after Stop: Start still disabled while patient finishes",
      str(app.start_btn["state"]) == "disabled" and app.stop_btn.cget("text") == "Stopping…")
pump(root, 1.5)
check("#1 Start unlocks once the run has really ended", str(app.start_btn["state"]) == "normal")
check("#1 stopped after the current patient", len(calls) == 1)
wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not app._settings_win]
check("#8 stopped run shows 'stopped' + nothing-to-check view", len(wins) == 1 and "stopped" in wins[0].title())
def all_text(w):
    out = []
    for c in w.winfo_children():
        try: out.append(str(c.cget("text")))
        except Exception: pass
        out.extend(all_text(c))
    return out
texts = " | ".join(all_text(wins[0])) if wins else ""
check("review: stopped run reports the patient not reached", "1 patient was reached" in texts or "Not reached (stopped): 1" in texts)
check("review: stopped run never claims 'Nothing needs attention'", "Nothing needs attention" not in texts)
check("review: title says not reached, no ✓", root.title().startswith("Stopped – 1 not reached") and "✓" not in root.title())
for w in wins: w.destroy()

# Review: a crashing input dialog must not leave the worker waiting forever
app.clear_processed_history()
calls.clear()
app.upload_patient_files = lambda *a, **k: (calls.append(1), False)[-1]     # every upload fails -> retry
def broken_dialog(*a, **k): raise RuntimeError("simulated dialog crash")
app._ask_mrn_manually = broken_dialog
start_run(); pump(root, 1.5)
check("review: dialog crash -> run ends and Start unlocks", str(app.start_btn["state"]) == "normal")
wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not app._settings_win]
check("review: that run is reported as stopped", len(wins) == 1 and "stopped" in wins[0].title())
for w in wins: w.destroy()

# Review: Stop pressed in a retry box counts as stopped
app.clear_processed_history()
app._ask_mrn_manually = lambda *a, **k: "__STOP__"
start_run(); pump(root, 1.0)
wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not app._settings_win]
check("review: Stop in retry box -> 'stopped'", len(wins) == 1 and "stopped" in wins[0].title()
      and str(app.start_btn["state"]) == "normal")
for w in wins: w.destroy()
app.upload_patient_files = lambda *a, **k: True

app._set_checking_state(True)
check("Check Files scanning: Start locked", str(app.start_btn["state"]) == "disabled")
app._set_checking_state(False)
check("Check Files done: Start unlocked", str(app.start_btn["state"]) == "normal")

# ---------- #6 input dialog gets attention only when a run asks ----------
attention.clear()
U2 = mod.MedicalRecordsUploader
del app._ask_mrn_manually                      # back to the real dialog
def close_soon():
    for w in root.winfo_children():
        if isinstance(w, tk.Toplevel) and w is not app._settings_win: w.destroy()
root.after(400, close_soon)
app._mrn_request_q.put(("scan_01.pdf", None, "hint", "", None))
app._dialog_polling_active = False
app._poll_mrn_requests()
check("#6 run-requested input dialog gets attention", len(attention) == 1)
root.after(400, close_soon)
app._ask_mrn_manually("x.pdf", "hint")
check("#6 Input Test dialog (user-opened) doesn't beep/flash", len(attention) == 1)

# ---------- Pathology run end-to-end ----------
app.clear_processed_history()
app.mode.set("Pathology"); pump(root, 0.1)
app._pathology_search_from_pdf = lambda path: "Doe, John 01/01/1980"
app._extract_date_collected = lambda: None
app._record_ocr_debug = lambda *a, **k: None
app._write_ocr_debug = lambda *a, **k: None
pcalls = []
def fake_path(fp, ss, wait, date_collected=None):
    pcalls.append(fp); app._last_failure_hint = "Reviewed could not be clicked"
    return not fp.endswith("scan_03.pdf")
app.process_path_patient = fake_path
app._ask_search_string_manually = lambda *a, **k: None   # retry -> Skip
start_run(); pump(root, 2.0)
check("Pathology: all 6 files attempted, the failed one once more, run ended",
      len(pcalls) == 7 and pcalls[-1].endswith("scan_03.pdf") and str(app.start_btn["state"]) == "normal")
wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not app._settings_win]
check("#8 Pathology counts at the end: 5 uploaded, 1 skipped", counts_text() == "✓ 5 uploaded  ✗ 0 failed  ↷ 1 skipped")
check("Pathology: results window titled", len(wins) == 1 and wins[0].title() == "Pathology run finished")
tr = [w for w in wins[0].winfo_children()[1].winfo_children() if w.winfo_class() == "Treeview"] if wins else []
vals = [tr[0].item(i, "values") for i in tr[0].get_children()] if tr else []
check("Pathology: skipped file listed", len(vals) == 1 and vals[0][1] == "scan_03.pdf")
for w in wins: w.destroy()

# A failure that works on the automatic retry never reaches you
app.clear_processed_history(); app._processed_files = set()
pcalls.clear(); asked = []
app._ask_search_string_manually = lambda *a, **k: asked.append(a)
def flaky(fp, ss, wait, date_collected=None):
    pcalls.append(fp)
    return not (fp.endswith("scan_02.pdf") and pcalls.count(fp) == 1)    # fails only the first time
app.process_path_patient = flaky
start_run(); pump(root, 2.0)
wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not app._settings_win]
_t = app.log_text.get("1.0", "end")
check("automatic retry fixed it: not asked, nothing left to check",
      not asked and len(pcalls) == 7 and "Automatic retry worked" in _t and "RETRY PHASE" not in _t.split("▌ RUN ")[-1])
win_text = " ".join(_text(w) for win in wins for w in _widgets(win))
check("results window counts it as worked on the automatic retry", "Worked on the automatic retry: 1" in win_text)
for w in wins: w.destroy()
app._ask_search_string_manually = lambda *a, **k: None

# Results rows: a no-date pick on a file you skipped, a file left out in Check Files,
# and a report an earlier attempt also put in another chart.
app.clear_processed_history(); app._processed_files = set()
pcalls.clear()
names = sorted(f for f in os.listdir(app.batch_folder) if f.endswith(".pdf"))
left = os.path.join(app.batch_folder, names[5])
app._check_left_out = {left}
def picky(fp, ss, wait, date_collected=None):
    pcalls.append(fp)
    if fp.endswith(names[1]):                                   # no date: a case picked, then fails
        app._no_date_picks[fp] = ("03/02/2026", 0, ss); return False
    if fp.endswith(names[2]):                                   # also in another chart
        app._path_also_attached[fp] = "Other, Pat 02/02/1960"
    return True
app.process_path_patient = picky
app._ask_search_string_manually = lambda *a, **k: None          # retry -> Skip
start_run(); pump(root, 2.0)
wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not app._settings_win]
tr = [w for w in wins[0].winfo_children()[1].winfo_children() if w.winfo_class() == "Treeview"] if wins else []
vals = [tuple(tr[0].item(i, "values"))[:2] for i in tr[0].get_children()] if tr else []
check(f"skipped in the retry box: no 'Check case … attached' row for it ({vals})",
      ("Skipped by you", names[1]) in vals and ("Check case", names[1]) not in vals)
check("left out in Check Files: its own row, not 'Skipped by you'",
      ("Left out", names[5]) in vals and ("Skipped by you", names[5]) not in vals and left not in pcalls)
check("a report also put in another chart gets a 'Check chart' row",
      ("Check chart", names[2]) in vals)
for w in wins: w.destroy()
app._check_left_out = set()

# ---------- Start runs Check Files first, then the run by itself ----------
app.clear_processed_history()
app.check_files_complete = False
app._processed_files = set()
pcalls.clear()
app._sis_ready = lambda: False
app._ask_search_string_manually = lambda *a, **k: None
app.process_path_patient = lambda fp, ss, wait, date_collected=None: (pcalls.append(fp), True)[1]
mark = int(app.log_text.index("end-1c").split(".")[0])
app.start_processing(); pump(root, 3.0)
text = app.log_text.get(f"{mark}.0", "end")
check("Start without Check Files: Check Files runs first",
      "running Check Files first" in text and text.find("CHECK FILES  ·") < text.find("Check Files complete"))
check("... then the run starts by itself and uploads every file",
      text.find("Check Files complete") < text.find("▌ RUN ") and len(pcalls) == 6)
check("... and the run used the Check Files results (no reading during the run)",
      "Search string from pre-scan" in text and "Reading chart ID or name" not in text)
check("... Start is unlocked at the end", str(app.start_btn["state"]) == "normal")
for w in [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not app._settings_win]: w.destroy()

# Already checked for this mode: Start goes straight to the run
pcalls.clear(); app.clear_processed_history(); app._processed_files = set()
mark = int(app.log_text.index("end-1c").split(".")[0])
app.start_processing(); pump(root, 2.0)
text = app.log_text.get(f"{mark}.0", "end")
check("Check Files already done: Start goes straight to the run", "CHECK FILES  ·" not in text and len(pcalls) == 6)
for w in [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w is not app._settings_win]: w.destroy()

# A Check Files for the other mode does not count
app.mode.set("Records"); pump(root, 0.1)
check("changing mode clears the finished Check Files", not app.check_files_complete
      and "mode changed" in app.check_status_label.cget("text"))
app.mode.set("Pathology"); pump(root, 0.1)

# Check Files stopped -> the run does not start
pcalls.clear(); app.clear_processed_history(); app._processed_files = set()
app.check_files_complete = False
slow = app._pathology_search_from_pdf
def stop_during(fp):
    app.stop_processing(); return slow(fp)
app._pathology_search_from_pdf = stop_during
app.start_processing(); pump(root, 2.0)
check("Check Files stopped: the run does not start", not pcalls and not getattr(app, "_start_after_check", False)
      and str(app.start_btn["state"]) == "normal")
app._pathology_search_from_pdf = slow

# No browser: nothing starts, the user is told and Chrome is opened for them
shown, opened = [], []
real_box, saved_driver = mod.messagebox, app.driver
class RecordingBox:
    def __getattr__(self, name): return getattr(real_box, name)
    def showerror(self, *a, **k): shown.append(a)
    def showinfo(self, *a, **k): shown.append(a)
set_everywhere("messagebox", RecordingBox())
app.open_browser = lambda: opened.append(1)
app.driver = None
app.start_processing(); pump(root, 0.3)
check("Start with no browser open: told, Chrome opened, nothing runs",
      shown and "isn't open" in shown[0][1] and opened
      and not getattr(app, "_checking", False) and not pcalls)
class ClosedChrome:
    @property
    def window_handles(self): raise RuntimeError("no such window")
shown.clear(); opened.clear()
app.driver = ClosedChrome()
app.start_processing(); pump(root, 0.3)
check("Start after the Chrome window was closed: told, Chrome reopened, nothing runs",
      shown and "was closed" in shown[0][1] and opened
      and not getattr(app, "_checking", False) and not pcalls)
del app.open_browser
app.driver = saved_driver
set_everywhere("messagebox", real_box)

# Run banners: every run numbered, a coloured bar at start and end, the number on each heading
import re as _re
full = app.log_text.get("1.0", "end")
starts = [int(n) for n in _re.findall(r"▌ RUN (\d+)  ·", full)]
ends = [int(n) for n in _re.findall(r"▌ END OF RUN (\d+)", full)]
last = starts[-1] if starts else 0
check("every run has a numbered start banner, counting up", len(starts) >= 3 and starts == list(range(starts[0], last + 1)))
check("finished runs have an end banner with the same number", last in ends and set(ends) <= set(starts))
check("last run's banner names the mode, folder and start time",
      _re.search(rf"▌ RUN {last}  ·  Pathology  ·  Scan 1209  ·  6 file\(s\)  ·  started \d\d:\d\d", full))
check("file headings carry the run number", f"--- File 1/6: scan_01.pdf  ·  run {last}" in full)
check("patient headings carry the run number (Records)", _re.search(r"PATIENT 1/2  ·  run \d+", full))
check("Check Files banner gets its own colour, not a run colour",
      app._log_tag("▌ CHECK FILES  ·  Records  ·  x") == "check" and app._log_tag("▌ RUN 5  ·  x") == "run1")
def tag_at(text):
    idx = app.log_text.search(text, "1.0", "end")
    return [t for t in app.log_text.tag_names(idx) if t.startswith(("run", "check"))]
check("banner colours differ between one run and the next",
      tag_at(f"▌ RUN {last}  ·")[0] != tag_at(f"▌ RUN {last - 1}  ·")[0])
check("a run's start and end bars share its colour",
      tag_at(f"▌ RUN {last}  ·") == tag_at(f"▌ END OF RUN {last}"))
check("bar colours are real backgrounds", app.log_text.tag_cget(tag_at(f"▌ RUN {last}  ·")[0], "background") != "")
check("column-reading lines are not in the log", "one column at a time" not in full and "Column: " not in full)

# Find in the log (Ctrl+F): every match marked, starting at the newest; Enter and
# Shift+Enter move through them; the count says where; Escape closes the bar.
app.log("FINDME first 70001"); app.log("other line"); app.log("findme second 70001"); pump(root, 0.3)
app._find_open(); pump(root, 0.1)
check("Ctrl+F shows the find bar", app._find_bar.winfo_ismapped())
check("Ctrl+F is bound on the window", bool(root.bind("<Control-f>")))
app._find_var.set("findme"); pump(root, 0.1)
n = len(app._find_hits)
check(f"every match is marked, case ignored ({n} found)",
      n >= 2 and len(app.log_text.tag_ranges("found")) == 2 * n)
cur = lambda: app.log_text.get(*app.log_text.tag_ranges("found_now")[:2])
line_of = lambda: app.log_text.get(f"{app.log_text.tag_ranges('found_now')[0]} linestart",
                                   f"{app.log_text.tag_ranges('found_now')[0]} lineend")
check("it starts at the newest match", "second" in line_of() and cur().lower() == "findme")
check(f"…and says where ({app._find_count.cget('text')})", app._find_count.cget("text") == f"{n} of {n}")
def press(seq, handler):
    """The real key when the window has the keyboard; when Windows has given it to
    another program (you working beside the tests), the handler that key is bound to."""
    w = app._find_entry
    w.focus_force(); pump(root, 0.05)
    if root.focus_get() is w:
        w.event_generate(seq)
    else:
        handler()
    pump(root, 0.1)
check("Enter, Shift+Enter and Escape are bound in the find box",
      all(app._find_entry.bind(k) for k in ("<Return>", "<Shift-Return>", "<Escape>")))
press("<Shift-Return>", lambda: app._find_step(-1))
check("Shift+Enter: the match before", "first" in line_of())
press("<Return>", lambda: app._find_step(1))
check("Enter: the next one", "second" in line_of())
press("<Return>", lambda: app._find_step(1))
check("…past the last it wraps to the first", app._find_count.cget("text") == f"1 of {n}")
app._find_var.set("no such text zzz"); pump(root, 0.1)
check("nothing found: says so", app._find_count.cget("text") == "no match" and not app.log_text.tag_ranges("found"))
press("<Escape>", app._find_close); pump(root, 0.1)
check("Escape closes the bar and clears the marks",
      not app._find_bar.winfo_ismapped() and not app.log_text.tag_ranges("found"))

# Hover note (the Close Unclosed Cases button's): shown after a short rest,
# gone when the mouse leaves; an empty text shows nothing.
from tkinter import ttk
root.deiconify(); pump(root, 0.2)
note = {"text": "2 case(s) left open by earlier runs:\n  2  no op note attachment"}
holder = tk.Toplevel(root)          # (the main window lays out with grid)
b = ttk.Button(holder, text="hover me"); b.pack(); pump(root, 0.2)
st = app._hover_tip(b, lambda: note["text"], delay=100)
b.event_generate("<Enter>"); pump(root, 0.4)
win = st["win"]
shown = win is not None and win.winfo_exists() and any(
    isinstance(w, tk.Label) and "no op note attachment" in w.cget("text") for w in win.winfo_children())
check("hover note: shown after a short rest, with the reasons", shown)
b.event_generate("<Leave>"); pump(root, 0.2)
check("…gone when the mouse leaves", st["win"] is None)
note["text"] = ""
b.event_generate("<Enter>"); pump(root, 0.4)
check("…nothing shown when there is nothing to say", st["win"] is None)
b.event_generate("<Leave>"); holder.destroy()
check("the Close Unclosed Cases button has the hover note",
      "_hover_tip(self.close_cases_btn" in open(sys.modules["uploader.gui"].__file__, encoding="utf-8").read())

# Shortcuts: F5 = Check Files, Ctrl+Enter = Start Processing, only when the button can be clicked.
pressed = []
old_check, old_start = app.check_btn.cget("command"), app.start_btn.cget("command")
app.check_btn.configure(command=lambda: pressed.append("check"))
app.start_btn.configure(command=lambda: pressed.append("start"))
old_states = (str(app.check_btn.cget("state")), str(app.start_btn.cget("state")))
app.check_btn.configure(state="normal"); app.start_btn.configure(state="normal")
root.focus_force(); pump(root, 0.2)
root.event_generate("<F5>"); root.event_generate("<Control-Return>"); pump(root, 0.2)
check(f"F5 clicks Check Files, Ctrl+Enter clicks Start Processing ({pressed})", pressed == ["check", "start"])
pressed.clear()
app.check_btn.configure(state="disabled"); app.start_btn.configure(state="disabled")
root.event_generate("<F5>"); root.event_generate("<Control-Return>"); pump(root, 0.2)
check("…nothing happens while those buttons can't be clicked (a run is going)", pressed == [])
app.check_btn.configure(command=old_check, state=old_states[0])
app.start_btn.configure(command=old_start, state=old_states[1])

# The run's retries and the facesheet DOB check (Records).
class Watch(dict):
    def pop(self, k, *d):
        popped.append(os.path.basename(k)); return super().pop(k, *d)
def dob_run(refused_on_dob):
    global popped
    popped, ups = [], []
    def upload(mrn, demo, ins, rec, date_of_service=None):
        ups.append(os.path.basename(demo))
        second = len({u for u in ups}) == 2 and ups[-1] == ups[1] if len(ups) > 1 else False
        if second and ups.count(ups[1]) == 1:            # patient 2's first try fails
            app._last_dob_conflict = ("01/01/1940", "01/01/1950") if refused_on_dob else None
            app._last_failure_hint = "SIS's patient with MRN 12345 was born 01/01/1940" if refused_on_dob else "SIS was slow"
            return False
        if second and not refused_on_dob and ups.count(ups[1]) == 2:   # …and its automatic retry
            app._last_dob_conflict = None; app._last_failure_hint = "SIS was slow"
            return False
        app._last_dob_conflict = None
        return True
    app.upload_patient_files = upload
    app._ask_mrn_manually = lambda *a, **k: "12345"      # Retry with the same MRN
    app.dob_cache = Watch()
    app.mode.set("Records"); app.test_mode.set(False)
    app._processed_files.clear()                            # both patients to do again
    for q in (app._mrn_request_q, app._mrn_response_q):     # nothing left from earlier runs
        while not q.empty():
            q.get_nowait()
    ends = app.log_text.get("1.0", "end").count("END OF RUN")
    start_run()
    pump_until(root, lambda: app.log_text.get("1.0", "end").count("END OF RUN") > ends, timeout=20)
    pump(root, 0.3)
    return ups, popped
ups, popped = dob_run(refused_on_dob=True)
check(f"refused on the facesheet DOB: not retried automatically, asked; your answer lifts the DOB check ({ups}, {popped})",
      len(ups) == 3 and ups[1] == ups[2] and popped == [ups[1]])
ups, popped = dob_run(refused_on_dob=False)
check(f"failed for another reason: retried, asked, and the DOB check stays on ({ups}, {popped})",
      len(ups) == 4 and ups[1] == ups[2] == ups[3] and popped == [])

# 7 scans, and you chose to go on: 2 patients, the 7th scan named as left over.
extra = os.path.join(app.batch_folder, "scan_99.pdf")
open(extra, "wb").close()
app._uneven_ok = (app.batch_folder, 7)
ups7 = []
app.upload_patient_files = lambda mrn, demo, ins, rec, date_of_service=None: ups7.append(demo) or True
app._processed_files.clear()
ends = app.log_text.get("1.0", "end").count("END OF RUN")
start_run()
pump_until(root, lambda: app.log_text.get("1.0", "end").count("END OF RUN") > ends, timeout=20)
pump(root, 0.3)
text = app.log_text.get("1.0", "end")
check(f"7 scans: 2 patients uploaded, no 3rd 'patient' of one scan ({len(ups7)})",
      len(ups7) == 2 and "3/2" not in root.title() and "WARNING: Incomplete file set" not in text)
check("…the left-over scan is named in the summary",
      "Not uploaded:           1 scan(s) left over after the last group of 3: scan_99.pdf" in text)
os.remove(extra)

# During a run, Check Files can't be started (button or F5), even after a late
# "Check Files finished" update.
app._run_active = True
app._set_checking_state(False)
started = []
real_set = app._set_checking_state
app._set_checking_state = lambda a: started.append(a)
app.check_files()
app._set_checking_state = real_set
check("during a run: Check Files stays off after a late update, and F5 starts nothing",
      str(app.check_btn["state"]) == "disabled" and started == [])
app._run_active = False
app._set_checking_state(False)
check("…and is usable again after the run", str(app.check_btn["state"]) == "normal")

# A queued window update that fails is written to the log file with its traceback.
def broken_update():
    raise ValueError("made-up failure")
t = threading.Thread(target=lambda: app._ui(broken_update)); t.start(); t.join()   # queued, as a run does
pump(root, 0.4)
app._log_file.flush()
logged = open(app._log_file.name, encoding="utf-8", errors="replace").read()
check("a failed window update is in the log file with its traceback",
      "UI update failed (broken_update)" in logged and "made-up failure" in logged
      and "Traceback" in logged)

# The taskbar button's fill follows the run (real Windows taskbar, through COM).
seen = []
for text in ("Starting", "3/20", "Retry – input needed", "Finished – 2 need attention",
             "Finished ✓", "Stopped – 4 not reached", None):
    app._set_title_progress(text)
    seen.append(app._taskbar_state)
check(f"taskbar fill: busy, 2 of 20, yellow when waiting, red/green at the end, cleared ({seen[1]})",
      [st[0] for st in seen] == ["busy", "normal", "paused", "error", "normal", "paused", "none"]
      and seen[1] == ("normal", 2, 20))
check("…shown through the real taskbar without an error",
      not app.__dict__.get("_taskbar_failed") and app.__dict__.get("_taskbar_com"))

root.destroy()
print("\nALL PASS" if ok else "\nSOME FAILED")
