"""The program's main class: startup, Start/Stop, run state and the F6/F10 macros.
Each part of its work is a mixin in its own module."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)
from .local_config import SITE_PROBLEM
from . import poppler
from .settings import SettingsMixin
from .gui import GuiMixin
from .ocr import OcrMixin
from .check_files import CheckFilesMixin
from .browser import BrowserMixin
from .cases import CasesMixin
from .attachments import AttachmentsMixin
from .records import RecordsMixin
from .pathology import PathologyMixin


def trim_logs(logs_dir, keep=3, most=30):
    """Before a new log starts: delete the logs that recorded no work (the program
    was only opened and closed), then keep every log that recorded a run or Check
    Files on the `keep` most recent days with work (at most `most` logs). Counting
    days, not logs, means restarting the program several times today never deletes
    yesterday's run log. (Logs name patients, so they are not kept for long.)"""
    logs = sorted(os.path.join(logs_dir, f) for f in os.listdir(logs_dir)
                  if f.startswith("upload_log_") and f.endswith(".txt"))
    worked, idle = [], []
    for path in logs:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if "\u258c " in text:                      # the RUN / CHECK FILES bars
            worked.append(path)
        else:
            idle.append((path, bool(re.search(r"Traceback|ERROR|CRITICAL|Something went wrong", text))))
    # A session with no work is deleted, except the newest one that recorded an
    # error (Chrome didn't open, a crash): kept so it can still be looked at.
    newest_error = next((p for p, err in reversed(idle) if err), None)
    for path, _err in idle:
        if path != newest_error:
            try:
                os.remove(path)
            except OSError:
                pass
    day = lambda p: os.path.basename(p)[len("upload_log_"):len("upload_log_") + 8]
    recent_days = sorted({day(p) for p in worked})[-keep:] if keep else []
    kept = [p for p in worked if day(p) in recent_days][-most:]
    for path in worked:
        if path not in kept:
            try:
                os.remove(path)
            except OSError:
                pass


class MedicalRecordsUploader(SettingsMixin, GuiMixin, OcrMixin, CheckFilesMixin, BrowserMixin, CasesMixin, AttachmentsMixin, RecordsMixin, PathologyMixin):
    def __init__(self, root):
        self.root = root
        self._base_title = "Medical Records Upload Automation"
        self.root.title(self._base_title)

        # Worker threads never touch Tk widgets directly. They queue log lines
        # and UI calls here; _pump_ui applies them on the main thread.
        self._main_thread = threading.current_thread()
        self._log_q = queue.Queue()
        self._ui_q = queue.Queue()

        self._script_dir = APP_DIR
        self._data_dir = DATA_DIR
        self._data_move_notes = _move_old_data(APP_DIR, DATA_DIR)
        self._config_path = os.path.join(self._data_dir, "window_config.json")
        self._settings = self._load_settings()
        self._look_note = self._apply_look()   # before any widget is built
        self._restore_window_geometry()

        self.driver = None
        self.batch_folder = ""
        self.processing = False
        self.mode = tk.StringVar(value="Records")  # "Records" or "Pathology"
        self.mode.trace_add("write", lambda *_: (self._folder_for_mode(), self._update_files_label(),
                                                 self._update_mode_ui()))
        self.test_mode = tk.BooleanVar(value=False)
        self.auto_close_case = tk.BooleanVar(value=True)    # Records default (Pathology unticks it)
        self.sis_check = tk.BooleanVar(value=True)   # look patients up in SIS during Check Files
        self.pause_between = tk.IntVar(value=0)
        self.est_secs_per_patient = tk.IntVar(value=30)

        # Processed-files history — persists across sessions so already-uploaded
        # files are skipped if the same batch folder is processed again.
        self._processed_path = os.path.join(self._data_dir, "processed_files.json")
        self._processed_files = self._load_processed_files()

        # MRN pre-scan cache: maps full demo file path -> MRN string
        self.mrn_cache = {}
        self.dob_cache = {}     # facesheet -> (MRN as read, its DOB): checked against SIS's row
        # Date-of-service cache: maps full demo file path -> MM/DD/YYYY string (Records mode)
        self.dos_cache = {}
        # Date-collected cache: maps full file path -> MM/DD/YYYY string (Pathology mode)
        self.date_collected_cache = {}
        # Report (Reported / Sign-out) date per file: only an upper limit for the case
        self.report_date_cache = {}
        # Files whose case was chosen without a readable date: path -> (case date, others, search)
        self._no_date_picks = {}
        # OCR replay: every Tesseract result for a file (no images), saved with
        # what finally worked, so past reports can be re-read after a change.
        self._ocr_tape = None
        self._ocr_tapes = {}
        self._ocr_reads = {}
        self.check_files_complete = False
        self._check_left_out = set()   # files left out by Check Files (SIS check)
        self._last_ocr_text = ""
        self._last_ocr_text_raw = ""
        self._ocr_stories = {}   # OCR debug: one history per scanned file
        # Live countdown state — written by processing thread, read by countdown thread
        self._eta_countdown_secs = 0
        self._eta_prefix = ""
        # Queues for worker<->main thread communication during Check Files and retry phase
        self._mrn_request_q = queue.Queue()
        self._mrn_response_q = queue.Queue()
        self._dialog_polling_active = False
        self._macro_queue = queue.Queue()
        # What already reached the chart this run, so a retry never uploads it twice.
        # Records:   demo file path -> {"mrn", "date", "types": set of attachment types}
        # Pathology: file path      -> {"search", "date"}
        self._uploaded_parts = {}
        self._path_uploaded = {}
        
        # Session data file — cleared on startup so the previous session's log is readable until next launch
        self._session_file_path = os.path.join(self._data_dir, "session_data.txt")
        with open(self._session_file_path, 'w', encoding='utf-8') as f:
            f.write(f"Session started: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("-" * 40 + "\n")

        # Log files go into data/logs/
        self._logs_dir = os.path.join(self._data_dir, "logs")
        os.makedirs(self._logs_dir, exist_ok=True)
        log_filename = f"upload_log_{time.strftime('%Y%m%d_%H%M%S')}.txt"
        log_file_path = os.path.join(self._logs_dir, log_filename)

        trim_logs(self._logs_dir)
        # Failure screenshots show patient charts: delete any older than 30 days.
        old_shots = 0
        cutoff = time.time() - 30 * 86400
        for name in os.listdir(self._logs_dir):
            if name.startswith("fail_") and name.lower().endswith(".png"):
                path = os.path.join(self._logs_dir, name)
                try:
                    if os.path.getmtime(path) < cutoff:
                        os.remove(path)
                        old_shots += 1
                except OSError:
                    pass
        self._startup_cleanup_note = (
            f"Deleted {old_shots} failure screenshot(s) older than 30 days." if old_shots else "")

        # Keep the file handle open for the session — much faster than
        # opening/closing on every log message
        self._log_lock = threading.Lock()
        self._log_file = open(log_file_path, 'a', encoding='utf-8')
        
        self.setup_gui()
        self.root.report_callback_exception = self._on_callback_error
        threading.excepthook = self._on_thread_error
        self._boxes_get_attention()
        self._refresh_close_cases_btn()
        self.root.after(100, self._pump_ui)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        if self._processed_load_error:
            self.log("WARNING: " + self._processed_load_error.replace("\n\n", " "))
            messagebox.showwarning("Processed History Unreadable", self._processed_load_error)
        profile_busy = self.close_existing_chrome()
        self.show_startup_instructions()
        if getattr(self, "_look_note", ""):
            self.log(self._look_note)
        if getattr(self, "_startup_cleanup_note", ""):
            self.log(self._startup_cleanup_note)
        for note in getattr(self, "_data_move_notes", []):
            self.log(note)
        if SITE_PROBLEM:
            self.log(f"⚠ app/data/site.json (this center's SIS address and doctors) is {SITE_PROBLEM}.")
            self.log("  Copy app/site.example.json to app/data/site.json and fill it in.")
        self._apply_saved_settings()
        self.root.after(60000, self._new_folder_tick)
        self._start_poppler_setup()
        # Auto-launch Chrome 800 ms after the GUI is visible, or, when another
        # Chrome has the profile, as soon as that one is closed.
        if profile_busy:
            self._watch_profile()
        else:
            self.root.after(800, self.open_browser)
        # self._start_macro_hotkeys()
        # self.root.after(200, self._poll_macro_queue)
    

    _BOX_FUNCS = ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel",
                  "askyesnocancel", "askretrycancel", "askquestion")

    def _boxes_get_attention(self):
        """Every message box brings the window back first. During a run the window
        is often minimized or behind Chrome, and a question (signed out of SIS, a
        scan missing, the wrong mode) waited there unseen while the run stood
        still. Now the window is restored and its taskbar button flashes."""
        for name in self._BOX_FUNCS:
            orig = getattr(messagebox, name)
            if getattr(orig, "_gets_attention", False):
                continue
            def box(*args, _orig=orig, **kwargs):
                app = getattr(messagebox, "_attention_app", None)
                if app is not None:
                    app._attention_before_box()
                return _orig(*args, **kwargs)
            box._gets_attention = True
            setattr(messagebox, name, box)
        messagebox._attention_app = self

    def _attention_before_box(self):
        """Main thread only. Restore and flash when the window isn't in front (the
        box makes its own sound, so no beep)."""
        try:
            if not self._on_main_thread():
                return
            if self.root.state() == "iconic" or self.root.focus_displayof() is None:
                self._get_attention(sound=False)
        except Exception:
            pass

    def _on_callback_error(self, exc_type, exc, tb):
        """An error inside a button, menu or timer of the window. Tk's own handler
        prints it to a console, which the shortcut doesn't have, so the click
        just did nothing. Now it is logged in full and shown (at most one box
        every 5 seconds, so a repeating timer can't flood the screen)."""
        detail = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            self.log(f"ERROR: {exc_type.__name__}: {exc}")
            self._log_file_only(detail)
        except Exception:
            pass
        self._on_callback_error_box(exc_type, exc)

    def _on_thread_error(self, args):
        """An error no one caught in a background thread (a run, Check Files,
        reading scans). Python prints it to a console the shortcut doesn't have,
        so it vanished: the work just stopped. Now it is logged in full and shown
        like a window error (from the window's thread, which Tk needs)."""
        if args.exc_type is SystemExit:
            return
        name = getattr(args.thread, "name", "background")
        try:
            self.log(f"ERROR in a background task ({name}): {args.exc_type.__name__}: {args.exc_value}")
            self._log_file_only("".join(traceback.format_exception(
                args.exc_type, args.exc_value, args.exc_traceback)))
        except Exception:
            pass
        try:
            self._ui(self._on_callback_error_box, args.exc_type, args.exc_value)
        except Exception:
            pass

    def _on_callback_error_box(self, exc_type, exc):
        """The 'Something went wrong' box, at most one every 5 seconds."""
        now = time.time()
        if now - self.__dict__.get("_last_error_box", 0) < 5:
            return
        self._last_error_box = now
        try:
            messagebox.showerror("Something went wrong",
                                 f"{exc_type.__name__}: {exc}\n\nThe details are in the log file "
                                 "(app/data/logs). The program keeps running.")
        except Exception:
            pass

    def _folder_missing(self):
        """True (and the user told) when the chosen folder is no longer there."""
        if self.batch_folder and not os.path.isdir(self.batch_folder):
            self.log(f"⚠ The folder is no longer there: {self.batch_folder}")
            messagebox.showerror(
                "Folder not found",
                f"This folder is no longer there:\n{self.batch_folder}\n\n"
                "It may have been moved or renamed, or its drive is not connected. "
                "Connect it, or pick the folder again with Browse.")
            return True
        return False

    def _start_poppler_setup(self):
        """Find the program's own Poppler, unpacking it from Setup/ the first time.
        In the background, so the window shows at once; reading a scan waits for it."""
        self._poppler_ready = threading.Event()
        def find():
            try:
                self._poppler_bin = poppler.ensure_poppler(log=self.log)
            finally:
                self._poppler_ready.set()
        threading.Thread(target=find, daemon=True).start()

    def _on_close(self):
        """Clean up when the window is closed."""
        # Check Files' reading threads keep the program alive until they are
        # done: stop them so the scans still queued are not read after closing.
        self._check_stop = True
        self._stop_preread()        # the same for the background pre-read
        self._save_settings()
        try:
            if getattr(self, '_hook_handle', None):
                ctypes.windll.user32.UnhookWindowsHookEx(self._hook_handle)
                self._hook_handle = None
        except Exception:
            pass
        try:
            self._log_file.close()
        except Exception:
            pass
        try:
            if self.driver:
                self.driver.quit()
        except Exception:
            pass
        self.root.destroy()

    def _session_log(self, entry):
        """Append one line to the session data file."""
        try:
            with open(self._session_file_path, 'a', encoding='utf-8') as f:
                f.write(f"[{time.strftime('%H:%M:%S')}] {entry}\n")
        except Exception:
            pass

    def close_existing_chrome(self):
        """At startup: if a Chrome window already has this program's profile,
        say so. Returns True then; the browser opens by itself once it closes."""
        try:
            if not self._profile_in_use():
                return False
        except Exception as e:
            self.log(f"Note: Could not check profile lock: {str(e)}")
            return False
        self.log("WARNING: a Chrome window using this program's profile is already open. "
                 "The browser opens by itself once it is closed.")
        messagebox.showwarning(
            "Chrome Profile In Use",
            "A Chrome window using this program's profile (SeleniumProfile) is already open.\n\n"
            "Please close it. The browser opens by itself once it is closed."
        )
        return True

    def show_startup_instructions(self):
        """Display startup instructions in the log"""
        self.log("Medical Records Upload is ready.")
        self.log("Choose Records or Pathology, pick the folder of scans with Browse, "
                 "then click Start Processing.")
        try:
            new, newest = self._whats_new()
        except Exception:
            new, newest = [], None
        if new:
            self.log("")
            self.log(f"What's new since you last opened the program ({len(new)}):")
            for head in new[:8]:
                self.log(f"  • {head}")
            if len(new) > 8:
                self.log(f"  … and {len(new) - 8} more (CHANGELOG.md in the program folder)")
        if newest:
            self._settings["changelog_seen"] = newest     # saved with the window settings

    _NOT_FOR_YOU = ("Tests:", "Code:")      # changelog entries that change nothing you see

    def _whats_new(self, path=None):
        """(headings added to CHANGELOG.md since the program was last opened, newest
        first; the newest heading). Nothing the first time, or when the last one
        seen is no longer there."""
        path = path or os.path.join(os.path.dirname(APP_DIR), "CHANGELOG.md")
        with open(path, encoding="utf-8") as fh:
            heads = [ln[3:].strip() for ln in fh if ln.startswith("## ")]
        if not heads:
            return [], None
        seen = self._settings.get("changelog_seen")
        if not seen or seen not in heads:
            return [], heads[0]
        return [h for h in heads[:heads.index(seen)] if not h.startswith(self._NOT_FOR_YOU)], heads[0]
    
    def _set_processing_state(self, active):
        """Enable or disable buttons based on whether processing is running.
        Called with False only when the worker thread has really finished."""
        self._run_active = active
        if active:
            self.start_btn['state'] = 'disabled'
            self.stop_btn.config(state='normal', text="Stop")
            self.check_btn['state'] = 'disabled'
        else:
            self.start_btn['state'] = 'normal'
            self.stop_btn.config(state='disabled', text="Stop")
            self.check_btn['state'] = 'normal'
            # The run may have finished this folder: tomorrow's may be waiting.
            try:
                self.root.after(1500, self._safe_switch_to_new_folder)
            except Exception:
                pass
        self._paint_run_buttons()
        self._keep_awake()
        self._lock_mode()

    def _safe_switch_to_new_folder(self):
        try:
            self._switch_to_new_folder()
        except Exception:
            pass

    def _lock_mode(self):
        """Records / Pathology can't be switched while a run or Check Files is going:
        the input boxes and the upload history would follow the new mode while
        the scans were read and uploaded in the old one."""
        busy = bool(self.__dict__.get("_run_active") or self.__dict__.get("_checking"))
        # The folder too: choosing another one mid-run emptied the MRNs read (and
        # typed) in Check Files, so the rest of the run read them all again.
        for widget in self.__dict__.get("_mode_radios", []) + [self.__dict__.get("browse_btn")]:
            try:
                widget.state(["disabled"] if busy else ["!disabled"])
            except Exception:
                pass
        self._refresh_close_cases_btn()

    def _keep_awake(self):
        """While a run or Check Files is going, Windows doesn't go to sleep (a long
        run left alone used to stop when the PC slept, and SIS could sign out).
        The screen may still turn off or lock: Chrome carries on. Called on the
        window's thread, which Windows ties the request to, for the program's life."""
        busy = bool(self.__dict__.get("_run_active") or self.__dict__.get("_checking"))
        if os.name != "nt" or busy == self.__dict__.get("_awake_held", False):
            return
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(
                ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if busy else 0))
            self._awake_held = busy
        except Exception:
            pass

    def _set_checking_state(self, active):
        """While Check Files is scanning, Start stays off: both share the
        manual-input dialogs, and a run would use a half-built cache."""
        self._checking = active
        # During a run Check Files stays off (it would reset what the run is using).
        running = getattr(self, "_run_active", False)
        self.check_btn['state'] = 'disabled' if (active or running) else 'normal'
        if not running:
            self.start_btn['state'] = 'disabled' if active else 'normal'
            # Stop also ends a Check Files scan (it can take a few minutes now
            # that it looks every patient up in SIS).
            self.stop_btn.config(state='normal' if active else 'disabled', text="Stop")
        self._paint_run_buttons()
        self._keep_awake()
        self._lock_mode()

    def start_processing(self):
        if getattr(self, "_run_active", False) or getattr(self, "_checking", False):
            return   # a run or Check Files is still going — never drive Chrome twice
        if self._after_show_in_sis(self.start_processing):
            return
        if not self._check_is_current():
            # Check Files first, then the run starts by itself: every question
            # (unreadable scans, patients SIS can't find) comes before the run.
            if not self.batch_folder:
                messagebox.showerror("Error", "Please select a batch folder first")
                return
            if self._folder_missing():
                return
            if not self._browser_alive():
                self._browser_closed_at_start()
                return
            self.log("Start Processing: running Check Files first, so every question comes "
                     "before the run. The run starts by itself afterwards.")
            self._start_after_check = True
            self.check_files()
            return
        if not self._browser_alive():
            self._browser_closed_at_start()
            return
        if self._folder_missing() or not self._reading_tools_ready():
            return
        self._stop_preread()
        self.processing = True
        self._stop_reason = ""
        if not self.check_files_complete:
            self._ocr_stories = {}       # no Check Files: the report starts with this run
        self._tesseract_cmd = self.tesseract_entry.get()
        self._set_processing_state(True)
        self._set_title_progress("Starting")
        self._save_settings()
        if self.mode.get() == "Pathology":
            threading.Thread(target=self.process_path_batch, daemon=True).start()
        else:
            threading.Thread(target=self.process_batch, daemon=True).start()

    def _browser_closed_at_start(self):
        """Start with no Chrome open (never opened, or its window was closed):
        open it now instead of starting a run that would fail every patient."""
        was_open = self.driver is not None
        self.log(("The Chrome window was closed. " if was_open else "Chrome isn't open. ")
                 + "Opening it now: sign in to SIS, then click Start Processing again.")
        messagebox.showinfo("Browser",
                            ("The Chrome window was closed. " if was_open else "Chrome isn't open. ")
                            + "It is opening now.\n\nSign in to SIS, then click Start Processing again.")
        self.open_browser()

    def _check_is_current(self):
        """Check Files has finished for this folder, mode and Test Mode setting."""
        return bool(self.check_files_complete) and getattr(self, "_checked_for", None) == (
            self.mode.get(), bool(self.test_mode.get()), self.batch_folder)

    def stop_processing(self):
        if getattr(self, "_checking", False) and not getattr(self, "_run_active", False):
            self._check_stop = True
            self.stop_btn.config(state='disabled', text="Stopping…")
            self._paint_run_buttons()
            self.log("Stopping Check Files after the current file...")
            return
        if not getattr(self, "_run_active", False):
            return
        self.processing = False
        # Start stays disabled until the worker actually ends (its finally
        # block calls _set_processing_state(False)); otherwise a second run
        # could start while this one is still clicking in Chrome.
        self.stop_btn.config(state='disabled', text="Stopping…")
        self._paint_run_buttons()
        self.log("Stopping after current patient... (Start unlocks when it's finished)")

    # ------------------------------------------------------------------
    # Macro Hotkeys  (F6 = Sign Case,  F10 = Delete File)
    # ------------------------------------------------------------------

    # def _start_macro_hotkeys(self):
    #     """Install a low-level keyboard hook on the main thread.
    #
    #     Running the hook on the main thread (rather than a background thread) is
    #     critical: tkinter's mainloop — and any nested event loop opened by
    #     simpledialog — pumps Windows messages naturally, so the callback fires
    #     without ever competing for the GIL.  A background-thread hook causes the
    #     callback to block waiting for the GIL whenever a modal dialog is open,
    #     which makes Windows time out and drop every keypress system-wide."""
    #     user32 = ctypes.windll.user32
    #
    #     WH_KEYBOARD_LL = 13
    #     WM_KEYDOWN     = 0x0100
    #     WM_SYSKEYDOWN  = 0x0104
    #     VK_F6          = 0x75
    #     VK_F10         = 0x79
    #
    #     class KBDLLHOOKSTRUCT(ctypes.Structure):
    #         _fields_ = [
    #             ("vkCode",      wintypes.DWORD),
    #             ("scanCode",    wintypes.DWORD),
    #             ("flags",       wintypes.DWORD),
    #             ("time",        wintypes.DWORD),
    #             ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    #         ]
    #
    #     HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_int,
    #                                   wintypes.WPARAM, wintypes.LPARAM)
    #
    #     def _callback(nCode, wParam, lParam):
    #         if nCode >= 0 and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
    #             vk = KBDLLHOOKSTRUCT.from_address(lParam).vkCode
    #             if vk == VK_F6:
    #                 self._macro_queue.put("sign_case")
    #                 return 1  # suppress — key never reaches Chrome or any other app
    #             if vk == VK_F10:
    #                 self._macro_queue.put("delete_file")
    #                 return 1
    #         return user32.CallNextHookEx(None, nCode, wParam, lParam)
    #
    #     # Keep a strong reference so the callback is never garbage-collected
    #     self._hook_proc = HOOKPROC(_callback)
    #     self._hook_handle = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc, None, 0)
    #     if not self._hook_handle:
    #         self.log("[Hotkey] ERROR: could not install keyboard hook")
    #     else:
    #         self.log("Hotkeys active — F6: Sign Case | F10: Delete File")

    # def _poll_macro_queue(self):
    #     """Called every 100 ms on the Tk main thread to dispatch hotkey actions."""
    #     try:
    #         while not self._macro_queue.empty():
    #             action = self._macro_queue.get_nowait()
    #             if action == "sign_case":
    #                 threading.Thread(target=self._sign_case_macro, daemon=True).start()
    #             elif action == "delete_file":
    #                 self._delete_file_macro()
    #     finally:
    #         self.root.after(100, self._poll_macro_queue)

    def _get_dos_from_page(self):
        """Read the DOS value from <strong>DOS</strong><span>MM/DD/YYYY</span> on the page."""
        try:
            el = WebDriverWait(self.driver, 5).until(
                EC.presence_of_element_located((
                    By.XPATH,
                    "//strong[contains(text(),'DOS')]/following-sibling::span[1]",
                ))
            )
            return el.text.strip()
        except TimeoutException:
            return None

    def _sign_case_macro(self):
        """F6: read DOS from the current page and sign the case."""
        if not self.driver:
            self.log("[F6] No browser open.")
            return
        try:
            dos = self._get_dos_from_page()
            if not dos:
                self.log("[F6] The case's DOS could not be read on this page — not signing "
                         "(open the case summary, or sign it in SIS)")
                return
            self.log(f"[F6] DOS: {dos}")
            wait = WebDriverWait(self.driver, 10)
            self.sign_department(wait, mrn="macro", target_date=dos)
        except Exception:
            self.log(f"[F6] Error: {traceback.format_exc()}")

    def _delete_file_macro(self):
        """F10: show a dropdown dialog for count + start row, then delete in a loop."""
        if not self.driver:
            self.log("[F10] No browser open.")
            return

        # ── Build the dialog ──────────────────────────────────────────────
        dialog = tk.Toplevel(self.root)
        dialog.title("Delete Files")
        dialog.resizable(False, False)
        dialog.withdraw()   # hide while building — prevents partial-render flash

        options = [str(n) for n in range(1, 11)]  # "1" … "10"
        result = [None, None]  # [loop_count, start_index]

        pad = {"padx": 12, "pady": 6}

        ttk.Label(dialog, text="How many files to delete?").grid(
            row=0, column=0, sticky=tk.W, **pad)
        count_var = tk.StringVar(value="3")
        count_box = ttk.Combobox(dialog, textvariable=count_var,
                                 values=options, state="readonly", width=6)
        count_box.grid(row=0, column=1, sticky=tk.W, **pad)

        ttk.Label(dialog, text="Start from row #:").grid(
            row=1, column=0, sticky=tk.W, **pad)
        start_var = tk.StringVar(value="1")
        start_box = ttk.Combobox(dialog, textvariable=start_var,
                                 values=options, state="readonly", width=6)
        start_box.grid(row=1, column=1, sticky=tk.W, **pad)

        def on_ok(event=None):
            result[0] = int(count_var.get())
            result[1] = int(start_var.get())
            dialog.destroy()

        def on_cancel(event=None):
            dialog.destroy()

        btn_frame = ttk.Frame(dialog)
        btn_frame.grid(row=2, column=0, columnspan=2, pady=(0, 10))
        ttk.Button(btn_frame, text="Delete", width=10, command=on_ok).pack(
            side=tk.LEFT, padx=6)
        ttk.Button(btn_frame, text="Cancel", width=10, command=on_cancel).pack(
            side=tk.LEFT, padx=6)

        dialog.bind("<Return>", on_ok)
        dialog.bind("<Escape>", on_cancel)

        # Calculate size, centre over main window, then show fully rendered
        dialog.update_idletasks()
        self.root.update_idletasks()
        rx = self.root.winfo_rootx() + self.root.winfo_width() // 2
        ry = self.root.winfo_rooty() + self.root.winfo_height() // 2
        dx = rx - dialog.winfo_width() // 2
        dy = ry - dialog.winfo_height() // 2
        dialog.geometry(f"+{dx}+{dy}")
        dialog.deiconify()          # reveal fully-built window at correct position
        dialog.attributes("-topmost", True)
        dialog.grab_set()
        dialog.lift()
        dialog.focus_force()

        dialog.wait_window()
        # ── Dialog closed ─────────────────────────────────────────────────

        if result[0] is None:   # cancelled
            return
        threading.Thread(
            target=self._run_delete_loop,
            args=(result[0], result[1]),
            daemon=True,
        ).start()

    def _run_delete_loop(self, loop_count, start_index):
        """Delete loop: always targets the same row slot; list shifts up after each delete."""
        self.log(f"[F10] Deleting {loop_count}x from row {start_index}")
        idx = start_index - 1  # 0-based
        for i in range(loop_count):
            try:
                wait = WebDriverWait(self.driver, 10)
                chevrons = wait.until(EC.presence_of_all_elements_located((
                    By.CSS_SELECTOR, "span.fa-chevron-circle-down.context-icon",
                )))
                if idx >= len(chevrons):
                    self.log(f"[F10] Only {len(chevrons)} deletable row(s) remain; stopping.")
                    break
                self.driver.execute_script(
                    "angular.element(arguments[0]).triggerHandler('click');", chevrons[idx]
                )
                time.sleep(0.4)
                delete_links = self.driver.find_elements(
                    By.XPATH, "//a[contains(@ng-click,'deleteAttachment')]"
                )
                visible_delete = next((l for l in delete_links if l.is_displayed()), None)
                if not visible_delete:
                    self.log(f"[F10] Delete link not visible at row {start_index}; stopping.")
                    break
                self.driver.execute_script(
                    "angular.element(arguments[0]).triggerHandler('click');", visible_delete
                )
                time.sleep(0.4)
                yes_btn = wait.until(EC.element_to_be_clickable((
                    By.CSS_SELECTOR, "[data-test-id='error-notification-yes-btn']",
                )))
                self.driver.execute_script("arguments[0].click();", yes_btn)
                # Wait for the row to actually disappear before moving to the next delete
                old_count = len(chevrons)
                try:
                    wait.until(lambda d: len(d.find_elements(
                        By.CSS_SELECTOR, "span.fa-chevron-circle-down.context-icon"
                    )) < old_count)
                except TimeoutException:
                    time.sleep(1.0)  # fallback if DOM doesn't update in time
                self.log(f"[F10] Deleted row {start_index} ({i + 1}/{loop_count})")
            except StaleElementReferenceException:
                time.sleep(0.3)
                continue
            except Exception:
                self.log(f"[F10] Error: {traceback.format_exc()}")
                break
        self.log("[F10] Delete macro complete.")
