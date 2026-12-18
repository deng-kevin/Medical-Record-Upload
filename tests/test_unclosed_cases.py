"""Close Unclosed Cases, the SIS check setting and the 'Result:' log lines.
Made-up MRNs, dates and file names only."""
import os, sys, json, types, tempfile, threading, importlib.util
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
def set_everywhere(name, value):
    for mm in [m] + [v for k, v in sorted(sys.modules.items()) if k.startswith("uploader.")]:
        if hasattr(mm, name):
            setattr(mm, name, value)

class El:
    text = ""
    def click(self): pass
    def send_keys(self, *a): pass
    def is_displayed(self): return True
    def get_attribute(self, n): return "panel-collapse collapse in"
    def find_element(self, *a): return El()
    def find_elements(self, *a): return []
class Driver:
    def find_element(self, *a): return El()
    def find_elements(self, by, sel): return [] if "ancestor::tr" in sel else [El()]
    def execute_script(self, *a): return None
class Var:
    def __init__(s, v): s.v = v
    def get(s): return s.v

data = tempfile.mkdtemp(prefix="unclosed_")
def make():
    u = U.__new__(U)
    u._data_dir = data
    u.logs = []; u.log = u.logs.append
    u._ui = lambda f, *a, **k: None
    return u
m.time.sleep = lambda s: None
set_everywhere("WebDriverWait", lambda d, t, **kw: types.SimpleNamespace(until=lambda c: El()))

def records_patient(missing=frozenset(), signed=True, sign_reason=None, mrn="70001", dos="11/18/2099"):
    """One Records patient with auto-close on: what the run leaves in the list."""
    u = make()
    u.driver = Driver()
    u._uploaded_parts, u._path_uploaded = {}, {}
    u._close_case_failures, u._incomplete_profiles = [], []
    u.auto_close_case = Var(True)
    for name in ("_dismiss_blockers", "_dismiss_attachment_modal"):
        setattr(u, name, lambda *a, **k: None)
    u._find_search_box = lambda w: El()
    u._click_search_result = lambda w, s, dob=None: True
    u._chart_conflicts_with_mrn = lambda mrn: False
    u._find_panel_by_date = lambda d, closest_fallback=False: El()
    u._note_failure = lambda step: None
    u.upload_single_attachment = lambda path, t, w, **kw: None
    req = U.REQUIRED_ATTACHMENT_TYPES
    u.check_profile_complete = lambda w: (not missing, set(req) - set(missing), set(missing))
    def sign(w, mrn, target_date=None):
        u._last_sign_incomplete = sign_reason
        return signed
    u.sign_department = sign
    global last_run; last_run = u
    u.upload_patient_files(mrn, r"C:\scan\20991118_001.pdf", r"C:\scan\20991118_002.pdf",
                           r"C:\scan\20991118_003.pdf", date_of_service=dos)
    return make()._load_unclosed()

path = os.path.join(data, "unclosed_cases.json")
items = records_patient(missing={"Signed Op Note"})
check("no op note attachment (only that missing): kept for Close Unclosed Cases",
      [(e["mrn"], e["date"], e["reason"]) for e in items] == [("70001", "11/18/2099", "no op note attachment")])
items = records_patient(missing={"Signed Op Note", "Medical Record"}, mrn="70002")
check("other files missing too: not kept (uploads are missing, closing won't help)",
      [e["mrn"] for e in items] == ["70001"])
items = records_patient(signed=False, mrn="70003")
check("closing failed with an error: kept", ("70003", "could not close (error)") in [(e["mrn"], e["reason"]) for e in items])
items = records_patient(signed=False, sign_reason="Specimen Results", mrn="70004")
check("Specimen Results unsigned: not kept (closing again gives the same answer)",
      "70004" not in [e["mrn"] for e in items])
items = records_patient(signed=False, mrn="70003")
check("the same case again: one entry, not two", [e["mrn"] for e in items].count("70003") == 1)
items = records_patient(signed=True, mrn="70003")
check("a later run closes it: it leaves the list", "70003" not in [e["mrn"] for e in items])
check("the list is saved in app/data (survives a restart)", os.path.isfile(path))

# Clear History forgets uploaded files, never the unclosed cases; later runs add to the list.
h = make()
h._processed_path = os.path.join(data, "processed_files.json")
h._processed_files = {"x.pdf"}; h._processed_entries = [{"filepath": "x.pdf"}]
open(h._processed_path, "w", encoding="utf-8").write("[]")
before = [(e["mrn"], e["date"]) for e in h._load_unclosed()]
check("(setup) the list has cases from earlier runs", len(before) >= 1)
h.clear_processed_history()
check("Clear History: the unclosed cases are all still listed",
      [(e["mrn"], e["date"]) for e in h._load_unclosed()] == before and not h._processed_files)
h._note_unclosed("74001", "12/01/2099", "after_clear_001.pdf", "no op note attachment")
check("a run after Clear History adds to the list, the older cases stay",
      [(e["mrn"], e["date"]) for e in h._load_unclosed()] == before + [("74001", "12/01/2099")])
h._forget_unclosed("74001", "12/01/2099")

# A damaged list file is kept aside (not silently overwritten)
bad_dir = tempfile.mkdtemp(prefix="unclosed_bad_")
b = U.__new__(U); b._data_dir = bad_dir; b.logs = []; b.log = b.logs.append; b._ui = lambda *a, **k: None
open(os.path.join(bad_dir, "unclosed_cases.json"), "w").write('[{"mrn": "7')
check("damaged list: read as empty", b._load_unclosed() == [])
kept = [f for f in os.listdir(bad_dir) if ".unreadable-" in f]
check("…the damaged file is kept aside, and the log says so",
      len(kept) == 1 and open(os.path.join(bad_dir, kept[0])).read() == '[{"mrn": "7'
      and any("could not be read" in l for l in b.logs))
b._note_unclosed("73001", "d", "f.pdf", "r")
check("…and a new list works", [e["mrn"] for e in b._load_unclosed()] == ["73001"])

# The button
u = make()
class Btn:
    def __init__(s): s.text, s.flags = "", set()
    def config(s, **k): s.text = k.get("text", s.text)
    def state(s, spec):
        for f in spec:
            s.flags.discard("disabled") if f.startswith("!") else s.flags.add(f)
u.close_cases_btn = Btn()
u._refresh_close_cases_btn()
check("button shows how many: 'Close Unclosed Cases (1)', usable",
      u.close_cases_btn.text == "Close Unclosed Cases (1)" and "disabled" not in u.close_cases_btn.flags)
u._run_active = True; u._refresh_close_cases_btn()
check("locked while a run is going", "disabled" in u.close_cases_btn.flags)
check("its tooltip says what the open case is waiting for",
      "1 case(s) left open" in u._close_cases_tip and u._close_cases_tip.count("\n  ") == 1)
tip = u._unclosed_summary([
    {"reason": "no op note attachment"}, {"reason": "no op note attachment"},
    {"reason": "phase times not all filled: 2 of 6 empty (SIS validation error)"},
    {"reason": "phase times not all filled: 1 of 6 empty (SIS validation error)"},
    {"reason": "no op note attachment"}, {}])
check(f"tooltip: by reason, most first, similar reasons as one",
      tip.splitlines()[1:4] == ["  3  no op note attachment", "  2  phase times not all filled",
                                "  1  (no reason noted)"] and tip.startswith("6 case(s)"))
check("no open cases: no tooltip", u._unclosed_summary([]) == "")

# Closing the picked cases
make()._note_unclosed("70005", "11/19/2099", r"C:\scan\x.pdf", "could not close (error)")
u = make()
u.processing = True
boxes = []
u._ui = lambda f, *a, **k: boxes.append(a)
u._log_banner = lambda text: u.logs.append(text)
u._stop_if_browser_gone = lambda: False
u._set_processing_state = lambda active: None
asked_op_note = {}
def close_one(mrn, date, check_op_note=False):
    asked_op_note[mrn] = check_op_note
    u._last_close_note = None if mrn == "70001" else "Specimen Results not completed"
    return mrn == "70001"
u._close_one_case = close_one
u._close_cases_worker(u._load_unclosed())
left = [e["mrn"] for e in make()._load_unclosed()]
check("closed case leaves the list, the one that failed stays", left == ["70005"])
check("summary says what happened", any("Closed 1 of 2" in str(b) for b in boxes) and u.processing is False)
log = "\n".join(map(str, u.logs)) if hasattr(u, "logs") else ""
check("each case's heading gives the reason as the earlier one, and each ends with its result",
      "(left open earlier: " in log and "→ Closed — taken off the list" in log
      and "→ Still open: Specimen Results not completed (stays on the list)" in log)
box = next(str(b) for b in boxes if "Closed 1 of 2" in str(b))
check("…and lists each case still open with why (no need to read the log)",
      "1 still open" in box and "MRN 70005" in box and "Specimen Results not completed" in box
      and "see the log" not in box)
check("the log gets the one-line summary", any(l.strip().startswith("Closed 1 of 2 case(s). 1 still open")
                                               for l in u.logs))
check("a case left open for its op note is checked for one first; one that failed with an error isn't",
      asked_op_note == {"70001": True, "70005": False})
kept = make()._load_unclosed()
check("the one still open gets its new reason (Specimen Results), keeping its date added",
      [(e["mrn"], e["reason"]) for e in kept] == [("70005", "Specimen Results not completed")]
      and kept[0]["when"])
u = make(); u.processing = True
u._ui = lambda f, *a, **k: None
u._log_banner = lambda text: None
u._stop_if_browser_gone = lambda: False
u._set_processing_state = lambda active: None
tried = []
def one(mrn, date, check_op_note=False):
    tried.append(mrn); u.processing = False      # Stop clicked during the first case
    return False
u._close_one_case = one
u._close_cases_worker([{"mrn": "1", "date": "d"}, {"mrn": "2", "date": "d"}])
check("Stop: no further cases tried", tried == ["1"])

# End of a run: cases that failed to close with an error are retried once
u = make(); u.processing = True
u._close_retry = [("72001", "11/18/2099", "a.pdf"), ("72002", "11/18/2099", "b.pdf")]
u._close_case_failures = [("72001", "a.pdf"), ("72002", "b.pdf")]
make()._note_unclosed("72001", "11/18/2099", "a.pdf", "could not close (error)")
make()._note_unclosed("72002", "11/18/2099", "b.pdf", "could not close (error)")
u._stop_if_browser_gone = lambda: False
u._close_one_case = lambda mrn, date: mrn == "72001"
u._retry_failed_closes()
mrns = [e["mrn"] for e in make()._load_unclosed()]
check("close retry: the one that closes leaves 'Case not closed' and the list",
      u._close_case_failures == [("72002", "b.pdf")] and "72001" not in mrns and "72002" in mrns)
check("…each tried once, then the list is empty for the next run", u._close_retry == [])
u._close_retry = [("72003", "d", "c.pdf")]; u.processing = False
u._close_one_case = lambda *a: (_ for _ in ()).throw(AssertionError("stopped: no retry"))
u._retry_failed_closes()
check("Stop clicked: no close retry", True)
records_patient(signed=False, mrn="72004")
check("a run keeps a close error for the retry (MRN, case date, file)",
      last_run._close_retry == [("72004", "11/18/2099", "20991118_001.pdf")])
records_patient(missing={"Signed Op Note"}, mrn="72005")
check("…but not a case left open for a missing op note", not last_run.__dict__.get("_close_retry"))

# Clicked while a run is going: says to wait (never silently nothing)
said = []
m.messagebox.showinfo = lambda *a, **k: said.append(a)
u = make(); u._run_active = True
u._load_unclosed = lambda: (_ for _ in ()).throw(AssertionError("must not start"))
u._close_unclosed_cases()
check("clicked during a run: a box says to wait, nothing starts", said and "Wait until" in said[0][1])

# SIS check setting
u = make()
u._check_folder = data; u._processed_files = set()
open(os.path.join(data, "a.pdf"), "wb").close()
u.mrn_cache = {os.path.join(data, "a.pdf"): "70001"}
u._sis_check_on = False
u._sis_ready = lambda: (_ for _ in ()).throw(AssertionError("SIS should not be used"))
note = u._check_patients_in_sis("Records", ["a.pdf"], [])
check("SIS check off in Settings: patients not looked up, and the log says why",
      "SIS check is off" in note)

# 'Result:' lines
u = make()
u._log_results(["DOE, JANE 01/01/2099", "DOE, JOHN 02/02/2099"])
check("each search row logged as 'Result: …'",
      u.logs == ["    Search returned 2 row(s)", "    Result: DOE, JANE 01/01/2099",
                 "    Result: DOE, JOHN 02/02/2099"])
u = make(); u._log_results([f"ROW {i}" for i in range(12)])
check("a long list: 8 rows, then how many more", u.logs[-1] == "    … and 4 more" and len(u.logs) == 10)

# The checklist, with a real window: untick the middle case, then "Close ticked cases".
import tkinter as tk
root = tk.Tk(); root.withdraw()
u = make(); u.root = root
cases = [{"mrn": m_, "date": "11/18/2099", "file": f"{m_}.pdf", "reason": "no op note attachment"}
         for m_ in ("71001", "71002", "71003")]
def drive():
    dlg = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dlg:
        return root.after(100, drive)
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    boxes_ = [w for w in walk(dlg[0]) if w.winfo_class() == "TCheckbutton"]
    sis_btns = [w for w in walk(dlg[0]) if w.winfo_class() == "TButton" and w.cget("text") == "SIS"]
    sis_btns[2].invoke()                 # look at the third case's patient first
    boxes_[1].invoke()
    [w for w in walk(dlg[0]) if w.winfo_class() == "TButton" and w.cget("text") == "Close ticked cases"][0].invoke()
root.after(200, drive)
looked = []
u._show_in_sis = lambda search, parent=None: looked.append(search)
picked = u._pick_unclosed(cases)
check("each case has an SIS button: it opens that patient (the chart only)", looked == ["71003"])
check("checklist: an unticked case is left out, the ticked ones are closed",
      [e["mrn"] for e in picked] == ["71001", "71003"])
def cancel():
    dlg = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dlg:
        return root.after(100, cancel)
    dlg[0].destroy()
root.after(200, cancel)
check("checklist closed or cancelled: nothing is closed", u._pick_unclosed(cases) == [])

# Mixed reasons: "Tick only:" ticks the cases left open for one reason; Copy MRNs
# copies the ticked ones' MRNs. One reason only: no chooser (nothing to choose).
mixed = [{"mrn": "71001", "date": "11/18/2099", "file": "a.pdf", "reason": "no op note attachment"},
         {"mrn": "71002", "date": "11/18/2099", "file": "b.pdf", "reason": "phase times not all filled"},
         {"mrn": "71003", "date": "11/19/2099", "file": "c.pdf", "reason": "no op note attachment"},
         {"mrn": "71003", "date": "11/20/2099", "file": "d.pdf", "reason": "no op note attachment"},
         {"mrn": "71004", "date": "11/21/2099", "file": "e.pdf",
          "reason": "phase times not all filled: 2 of 6 empty (SIS validation error)"}]
seen = {}
def drive_mixed():
    dlg = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dlg:
        return root.after(100, drive_mixed)
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    combo = [w for w in walk(dlg[0]) if w.winfo_class() == "TCombobox"]
    seen["choices"] = list(combo[0].cget("values")) if combo else []
    if combo:
        combo[0].current(1)                    # the most common reason first
        combo[0].event_generate("<<ComboboxSelected>>"); root.update()
    btn = lambda t: [w for w in walk(dlg[0]) if w.winfo_class() == "TButton" and w.cget("text") == t][0]
    btn("Copy MRNs").invoke(); root.update()
    seen["clip"] = root.clipboard_get()
    seen["copied"] = btn("Copied 2 MRN(s) ✓") is not None
    btn("Close ticked cases").invoke()
root.after(200, drive_mixed)
picked = u._pick_unclosed(mixed)
check(f"mixed reasons: a 'Tick only' chooser with each reason (its main part) and its count ({seen.get('choices')})",
      seen.get("choices") == ["All (5)", "no op note attachment (3)", "phase times not all filled (2)"])
check("…choosing 'no op note' ticks only those cases",
      [e["file"] for e in picked] == ["a.pdf", "c.pdf", "d.pdf"])
check(f"…Copy MRNs copies the ticked ones, each MRN once ({seen.get('clip')})",
      seen.get("clip") == "71001, 71003" and seen.get("copied"))
def no_chooser():
    dlg = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dlg:
        return root.after(100, no_chooser)
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    seen["combo1"] = any(w.winfo_class() == "TCombobox" for w in walk(dlg[0]))
    dlg[0].destroy()
root.after(200, no_chooser)
u._pick_unclosed(cases)
check("one reason only: no 'Tick only' chooser", seen.get("combo1") is False)

# Delete on a row: off the list for good (the file too), without closing it; Undo delete
# puts it back; the other rows' ticks and the reason counts follow.
was_listed = make()._load_unclosed()
u._save_unclosed([dict(e) for e in mixed])
on_file = lambda: [e["file"] for e in make()._load_unclosed()]
def drive_delete():
    dlg = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dlg:
        return root.after(100, drive_delete)
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    def btns(t): return [w for w in walk(dlg[0]) if w.winfo_class() == "TButton" and w.cget("text") == t]
    def rows(): return [w.cget("text").split("  ·  ")[2] for w in walk(dlg[0])
                        if w.winfo_class() == "TCheckbutton" and w.cget("text").startswith("MRN ")]
    def choices(): return [list(w.cget("values")) for w in walk(dlg[0]) if w.winfo_class() == "TCombobox"][0]
    try:
        seen["undo_off"] = btns("Undo delete")[0].instate(["disabled"])
        [w for w in walk(dlg[0]) if w.winfo_class() == "TCheckbutton"][3].invoke()   # untick d.pdf
        btns("Delete")[2].invoke(); root.update()          # c.pdf: same MRN as d.pdf, other date
        seen["after1"] = (rows(), on_file(), choices())
        btns("Delete")[0].invoke(); root.update()          # a.pdf
        seen["after2"] = (rows(), on_file())
        btns("Undo delete")[0].invoke(); root.update()     # a.pdf is back, first
        seen["undone"] = (rows(), sorted(on_file()))
        u._forget_unclosed, keep = (lambda *a: None), u._forget_unclosed   # the file can't be changed
        btns("Delete")[0].invoke(); root.update()
        u._forget_unclosed = keep
        seen["failed"] = rows()
        btns("Close ticked cases")[0].invoke()
    except Exception as e:
        seen["error"] = repr(e); dlg[0].destroy()
warned = []
m.messagebox.showwarning = lambda *a, **k: warned.append(a)
root.after(200, drive_delete)
picked = u._pick_unclosed(mixed)
check(f"Delete: the case leaves the window and the saved list, its other case stays ({seen.get('error')})",
      seen.get("after1", [0, 0])[:2] == (["a.pdf", "b.pdf", "d.pdf", "e.pdf"],) * 2)
check("…the reason counts follow", seen.get("after1", [0, 0, 0])[2]
      == ["All (4)", "no op note attachment (2)", "phase times not all filled (2)"])
check("…Undo delete puts the last one back in its place, in the saved list too",
      seen.get("undo_off") and seen.get("after2") == (["b.pdf", "d.pdf", "e.pdf"],) * 2
      and seen.get("undone") == (["a.pdf", "b.pdf", "d.pdf", "e.pdf"],) * 2)
check("…a list that can't be changed: says so and keeps the case",
      len(warned) == 1 and seen.get("failed") == ["a.pdf", "b.pdf", "d.pdf", "e.pdf"])
check("…a deleted case isn't closed, and an unticked one stays unticked",
      [e["file"] for e in picked] == ["a.pdf", "b.pdf", "e.pdf"])
check("…the log says it was deleted, not closed",
      any("71003, case 11/19/2099 deleted from the list (not closed in SIS)" in l for l in u.logs))
def delete_all():
    dlg = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dlg:
        return root.after(100, delete_all)
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    def btns(t): return [w for w in walk(dlg[0]) if w.winfo_class() == "TButton" and w.cget("text") == t]
    while btns("Delete"):
        btns("Delete")[0].invoke(); root.update()
    seen["none_left"] = btns("Close ticked cases")[0].instate(["disabled"])
    dlg[0].destroy()
u._save_unclosed([dict(e) for e in cases])
root.after(200, delete_all)
check("every case deleted: nothing to close, the saved list is empty",
      u._pick_unclosed(cases) == [] and seen.get("none_left") and on_file() == [])
u._save_unclosed(was_listed)        # as it was, for the checks below

# "Also accept op notes that aren't signed": off each time, and passed on only when ticked.
def tick_unsigned(tick):
    def drive_it():
        dlg = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        if not dlg:
            return root.after(100, drive_it)
        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)
        box = [w for w in walk(dlg[0]) if w.winfo_class() == "TCheckbutton" and "aren't signed" in w.cget("text")]
        seen["unsigned_box"] = len(box)
        if tick:
            box[0].invoke()
        [w for w in walk(dlg[0]) if w.winfo_class() == "TButton" and w.cget("text") == "Close ticked cases"][0].invoke()
    root.after(200, drive_it)
    u._pick_unclosed(cases if tick is not None else [dict(cases[0], reason="could not close (error)")])
    return u._accept_unsigned
check("accept unsigned op notes: off unless ticked, and off again the next time",
      [tick_unsigned(False), tick_unsigned(True), tick_unsigned(False)] == [False, True, False])
tick_unsigned(None)
check("…not offered when no case waits for an op note", seen["unsigned_box"] == 0)
calls = []
v = make(); v.processing = True; v._log_banner = lambda *a: None; v._stop_if_browser_gone = lambda: False
v._close_one_case = lambda mrn, date, **k: calls.append(k) or False
v._close_cases_worker([dict(cases[0])], True); v.processing = True; v._close_cases_worker([dict(cases[0])])
check("…ticked: passed to each case; otherwise never",
      calls == [{"check_op_note": True, "unsigned_ok": True}, {"check_op_note": True}])

# The results window offers the same checklist when cases were left open.
import tkinter.font as tkfont
u = make(); u.root = root
u._log_bold_font = tkfont.Font(root=root, weight="bold")
u._set_title_progress = lambda t=None: None
u._get_attention = lambda win=None, sound=True: None
opened = []
u._close_unclosed_cases = lambda: opened.append(True)
def results_buttons():
    win = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][-1]
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    return win, {w.cget("text"): w for w in walk(win) if w.winfo_class() == "TButton"}
n_open = len(u._load_unclosed())
u._show_run_results("Records", "1m", [("Successful", 1)], [("Case not closed", "a.pdf", "", "", "")], False)
win, btns = results_buttons()
label = f"Close Unclosed Cases ({n_open})…"
check("Records results with open cases: 'Close Unclosed Cases (N)…' offered", label in btns)
btns[label].invoke()
check("…it closes the results and opens the checklist", opened == [True] and not win.winfo_exists())
u._show_run_results("Pathology", "1m", [("Successful", 1)], [], False)
win, btns = results_buttons()
check("Pathology results: not offered", not any(t.startswith("Close Unclosed") for t in btns))
check("…and no Copy MRNs when nothing needs a look", not any(t.startswith("Copy MRNs") for t in btns))
win.destroy()

# Copy MRNs: every MRN in the list, once each, comma-separated (made-up numbers).
rows = [("Upload failed", "a.pdf", "Patient 1 · MRN 70001", "", ""),
        ("Case not closed", "b.pdf", "MRN 70002", "", ""),
        ("Incomplete profile", "b.pdf", "MRN 70002", "Missing: Signed Op Note", ""),
        ("No MRN", "c.pdf", "Patient 4", "Could not read the MRN", ""),
        ("Skipped by you", "d.pdf", "Patient 5 · MRN 70005", "", ""),
        ("Case not closed", "e.pdf", "MRN 70006", "", "")]
u._show_run_results("Records", "1m", [("Successful", 3), ("Failed", 1)], rows, False)
win, btns = results_buttons()
check("Records results: 'Copy MRNs (3)' (each MRN once; not the skipped one or the unread one)",
      "Copy MRNs (3)" in btns)
btns["Copy MRNs (3)"].invoke(); root.update()
check("…copies them comma-separated", win.clipboard_get() == "70001, 70002, 70006")
win, btns = results_buttons()
check("…and the button says so", "Copied 3 MRN(s) ✓" in btns)
# Show in SIS: opens the selected row's patient (MRN or Pathology search).
shown = []
u._show_in_sis = lambda search, parent=None: shown.append(search)
tree = [w for w in (lambda f: f(f, win))(lambda f, w: [w] + [x for c in w.winfo_children() for x in f(f, c)])
        if w.winfo_class() == "Treeview"][0]
tree.selection_set(tree.get_children()[1]); root.update()
check("Records results: 'Show in SIS' offered", "Show in SIS" in btns)
btns["Show in SIS"].invoke()
check("…it opens the selected row's MRN", shown == ["70002"])
win.destroy()
u._show_run_results("Records", "1m", [("Successful", 3)], [("No MRN", "c.pdf", "Patient 4", "", "")], False)
win, btns = results_buttons()
check("…not offered when no row names a patient", "Show in SIS" not in btns)
win.destroy()
check("Pathology: a chart-number search counts as an MRN, a name + DOB search doesn't",
      u._failed_mrns([("Upload failed", "x.pdf", "Search: 123456", "", ""),
                      ("Upload failed", "y.pdf", "Search: DOE JANE 01/01/1990", "", "")]) == ["123456"])
root.destroy()
print("\nALL PASS" if ok else "\nSOME FAILED")
