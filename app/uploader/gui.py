"""The window: layout, the log, dialogs, the results window, progress and countdown."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)
from .local_config import SIS_URL


class GuiMixin:
        
    def setup_gui(self):
        # Main container
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Settings: their own window, so opening them never squeezes the log.
        # The URL and Tesseract path rarely change; the window opens by itself
        # when Tesseract can't be found.
        self._settings_visible = False
        top_row = ttk.Frame(main_frame)
        top_row.grid(row=0, column=0, columnspan=2, sticky=(tk.W, tk.E))
        self.settings_toggle_btn = ttk.Button(top_row, text="⚙ Settings", command=self._toggle_settings)
        self.settings_toggle_btn.pack(side=tk.LEFT)
        # Test Mode warning on the main window, so it can't be left on unseen
        self.test_mode_label = ttk.Label(top_row, text="", foreground="#b26a00", font=("Segoe UI", 9, "bold"))
        self.test_mode_label.pack(side=tk.LEFT, padx=(10, 0))

        self._settings_win = win = tk.Toplevel(self.root)
        win.withdraw()
        win.title("Settings")
        win.resizable(False, False)
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", lambda: self._toggle_settings(show=False))
        win.bind("<Escape>", lambda e: self._toggle_settings(show=False))
        config_frame = ttk.LabelFrame(win, text="Connection and testing", padding="10")
        config_frame.pack(fill=tk.X, padx=12, pady=(12, 6))
        self._config_frame = config_frame

        ttk.Label(config_frame, text="SIS Complete URL:").grid(row=0, column=0, sticky=tk.W)
        self.url_entry = ttk.Entry(config_frame, width=50)
        self.url_entry.grid(row=0, column=1, padx=5)
        self.url_entry.insert(0, SIS_URL)   # from app/data/site.json
        
        ttk.Label(config_frame, text="Tesseract Path:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.tesseract_entry = ttk.Entry(config_frame, width=50)
        self.tesseract_entry.grid(row=1, column=1, padx=5)
        self.tesseract_entry.insert(0, r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        ttk.Button(config_frame, text="Browse", command=self.browse_tesseract).grid(row=1, column=2)

        # Test mode checkbox + Input Test button: testing only, so they live here.
        # While Test Mode is on, the settings button says so even when folded.
        test_row_frame = ttk.Frame(config_frame)
        test_row_frame.grid(row=2, column=0, columnspan=3, sticky=tk.W, pady=(5, 0))
        ttk.Checkbutton(test_row_frame, text="Test Mode (one patient or file: the first not uploaded yet)",
                        variable=self.test_mode).pack(side=tk.LEFT)
        ttk.Button(test_row_frame, text="Input Test",
                   command=self._test_mrn_dialog).pack(side=tk.LEFT, padx=(10, 0))
        self.test_mode.trace_add("write", lambda *_: self._refresh_settings_button())

        # SIS check: Check Files looks every patient up in SIS (nothing uploaded).
        ttk.Checkbutton(config_frame,
                        text="SIS check: look patients up in SIS during Check Files",
                        variable=self.sis_check).grid(row=4, column=0, columnspan=3,
                                                      sticky=tk.W, pady=(5, 0))

        # Look of the window (Sun Valley theme). It is drawn when the window is built.
        if "win11_look" not in self.__dict__:
            self.win11_look = tk.BooleanVar(value=True)
        ttk.Checkbutton(config_frame,
                        text="Windows 11 look (takes effect the next time the program opens)",
                        variable=self.win11_look).grid(row=5, column=0, columnspan=3,
                                                       sticky=tk.W, pady=(5, 0))

        # Pause between patients (0 by default; only for watching a run slowly)
        pause_frame = ttk.Frame(config_frame)
        pause_frame.grid(row=3, column=0, columnspan=3, sticky=tk.W, pady=(5, 0))
        ttk.Label(pause_frame, text="Pause between patients (seconds):").pack(side=tk.LEFT)
        pause_spin = ttk.Spinbox(pause_frame, from_=0, to=30, textvariable=self.pause_between, width=10)
        pause_spin.pack(side=tk.LEFT, padx=5)
        ttk.Label(pause_frame, text="(0 = no pause, useful for watching)").pack(side=tk.LEFT)

        tools = ttk.LabelFrame(win, text="Help", padding="10")
        tools.pack(fill=tk.X, padx=12, pady=6)
        ttk.Button(tools, text="Troubleshooting Guide",
                   command=self.show_troubleshooting).pack(side=tk.LEFT)
        ttk.Label(win, text="Changes are saved when you start a run or close the program.",
                  foreground="#666666").pack(anchor=tk.W, padx=14)
        ttk.Button(win, text="Close", command=lambda: self._toggle_settings(show=False)).pack(
            anchor=tk.E, padx=12, pady=(6, 12))
        
        # Processing Options
        options_frame = ttk.LabelFrame(main_frame, text="Processing Options", padding="10")
        options_frame.grid(row=2, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)

        # Mode toggle — Records or Pathology
        mode_frame = ttk.Frame(options_frame)
        mode_frame.grid(row=0, column=0, columnspan=3, sticky=tk.W, pady=2)
        ttk.Label(mode_frame, text="Mode:").pack(side=tk.LEFT, padx=(0, 8))
        # Locked while a run or Check Files is going (_lock_mode): the mode decides
        # which input box comes up and what is recorded for each upload.
        self._mode_radios = [
            ttk.Radiobutton(mode_frame, text="Records", variable=self.mode, value="Records"),
            ttk.Radiobutton(mode_frame, text="Pathology", variable=self.mode, value="Pathology")]
        self._mode_radios[0].pack(side=tk.LEFT, padx=(0, 10))
        self._mode_radios[1].pack(side=tk.LEFT)

        # Auto-close case checkbox
        auto_close_frame = ttk.Frame(options_frame)
        auto_close_frame.grid(row=1, column=0, columnspan=3, sticky=tk.W, pady=2)
        self.auto_close_chk = ttk.Checkbutton(auto_close_frame,
                        text="Auto-close case after upload (checks required files first)",
                        variable=self.auto_close_case)
        self.auto_close_chk.pack(side=tk.LEFT)
        # Cases a run couldn't close (a close error, or no op note attachment).
        self.close_cases_btn = ttk.Button(auto_close_frame, text="Close Unclosed Cases",
                                          command=self._close_unclosed_cases)
        self.close_cases_btn.pack(side=tk.LEFT, padx=(12, 0))
        # Hover: what the open cases are waiting for, by reason.
        self._hover_tip(self.close_cases_btn, lambda: self.__dict__.get("_close_cases_tip", ""))


        # Batch folder selection
        folder_frame = ttk.LabelFrame(main_frame, text="Scanned Files", padding="10")
        folder_frame.grid(row=3, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        
        ttk.Label(folder_frame, text="Batch Folder:").grid(row=0, column=0, sticky=tk.W)
        # Read-only: the folder is chosen with Browse (a typed path was ignored).
        self.folder_entry = ttk.Entry(folder_frame, width=50, state="readonly")
        self.folder_entry.grid(row=0, column=1, padx=5)
        self.browse_btn = ttk.Button(folder_frame, text="Browse", command=self.browse_folder)
        self.browse_btn.grid(row=0, column=2)
        self.check_btn = ttk.Button(folder_frame, text="Check Files", command=self.check_files)
        self.check_btn.grid(row=0, column=3, padx=(5, 0))

        self.files_label = ttk.Label(folder_frame, text="Files found: 0")
        self.files_label.grid(row=1, column=0, columnspan=2, pady=5, sticky=tk.W)

        self.check_status_label = ttk.Label(folder_frame, text="Pre-scan: not run", foreground="gray")
        self.check_status_label.grid(row=1, column=2, columnspan=2, sticky=tk.W, padx=5)

        # Control buttons: Start is the big one; Stop turns red while it can be used
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=4, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=10)
        big = ("Segoe UI", 11, "bold")
        self.start_btn = tk.Button(button_frame, text="▶  Start Processing", command=self.start_processing,
                                   font=big, relief=tk.FLAT, cursor="hand2", padx=22, pady=7, borderwidth=0)
        self.start_btn.pack(side=tk.LEFT)
        self.stop_btn = tk.Button(button_frame, text="Stop", command=self.stop_processing, state='disabled',
                                  font=big, relief=tk.FLAT, padx=16, pady=7, borderwidth=0)
        self.stop_btn.pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(button_frame, text="Copy OCR Debug", command=self._copy_ocr_debug).pack(side=tk.RIGHT)
        ttk.Button(button_frame, text="Open Browser", command=self.open_browser).pack(side=tk.RIGHT, padx=(0, 6))
        ttk.Button(button_frame, text="Clear History…",
                   command=self._confirm_clear_history).pack(side=tk.RIGHT, padx=(0, 6))
        self._paint_run_buttons()

        # Progress section
        progress_frame = ttk.LabelFrame(main_frame, text="Progress", padding="10")
        progress_frame.grid(row=5, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)

        self.progress_var = tk.StringVar(value="Ready")
        ttk.Label(progress_frame, textvariable=self.progress_var).grid(row=0, column=0, sticky=tk.W)

        self.progress_bar = ttk.Progressbar(progress_frame, mode='determinate')
        self.progress_bar.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=5)

        # Live counts for the current run (shown once a run starts)
        self._counts_frame = ttk.Frame(progress_frame)
        self._counts_frame.grid(row=2, column=0, sticky=tk.W)
        self._count_labels = {}
        for key in ("uploaded", "failed", "skipped"):
            lbl = ttk.Label(self._counts_frame, text="", font=("Segoe UI Symbol", 10, "bold"))
            lbl.pack(side=tk.LEFT, padx=(0, 18))
            self._count_labels[key] = lbl
        self._counts_frame.grid_remove()

        # Log section
        log_frame = ttk.LabelFrame(main_frame, text="Log", padding="10")
        log_frame.grid(row=6, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)

        self.log_text = scrolledtext.ScrolledText(log_frame, height=15, width=90)
        self.log_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        if ttk.Style(self.root).theme_use().startswith("sun-valley"):
            # Windows 11 look: the log stays white, framed like the theme's text boxes.
            self.log_text.configure(background="#ffffff", relief=tk.FLAT, borderwidth=0,
                                    highlightthickness=1, highlightbackground="#d9d9d9",
                                    highlightcolor="#d9d9d9", padx=4, pady=2)
        # Colours for the log (chosen automatically from the ✓ / ⚠ / ✗ markers)
        base_font = tkfont.nametofont(self.log_text.cget("font"))
        bold_font = base_font.copy()
        bold_font.configure(weight="bold")
        self._log_bold_font = bold_font   # keep a reference so Tk doesn't drop it
        self.log_text.tag_configure("ok",   foreground="#1a7f37")
        self.log_text.tag_configure("warn", foreground="#b26a00")
        self.log_text.tag_configure("err",  foreground="#c62828", font=bold_font)
        self.log_text.tag_configure("skip", foreground="#777777")
        self.log_text.tag_configure("head", font=bold_font)
        # Run banners: a coloured bar at the start and end of every run, a
        # different colour per run, so scrolling up shows where each run begins.
        for i, colour in enumerate(self._RUN_COLOURS):
            self.log_text.tag_configure(f"run{i}", background=colour, foreground="white",
                                        font=bold_font, spacing1=6, spacing3=6)
        self.log_text.tag_configure("check", background="#455a64", foreground="white",
                                    font=bold_font, spacing1=6, spacing3=6)
        self._setup_log_find(log_frame)
        self._setup_shortcuts()

        # Make the window resizable
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(6, weight=1)
        progress_frame.columnconfigure(0, weight=1)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
    
    # ------------------------------------------------------------------ #
    #  Find in the log (Ctrl+F)                                           #
    # ------------------------------------------------------------------ #

    def _setup_log_find(self, log_frame):
        """A find bar under the log, hidden until Ctrl+F: every match is marked,
        Enter / ▼ goes to the next, Shift+Enter / ▲ to the one before, Escape
        closes it. It starts at the newest match (the end of the log)."""
        bar = ttk.Frame(log_frame)
        self._find_bar = bar
        self._find_var = tk.StringVar()
        self._find_hits, self._find_at = [], -1
        ttk.Label(bar, text="Find in log:").pack(side=tk.LEFT)
        self._find_entry = ttk.Entry(bar, textvariable=self._find_var, width=32)
        self._find_entry.pack(side=tk.LEFT, padx=(6, 4))
        ttk.Button(bar, text="▲", width=3, command=lambda: self._find_step(-1)).pack(side=tk.LEFT)
        ttk.Button(bar, text="▼", width=3, command=lambda: self._find_step(1)).pack(side=tk.LEFT,
                                                                                   padx=(2, 0))
        self._find_count = ttk.Label(bar, text="", foreground="#555555")
        self._find_count.pack(side=tk.LEFT, padx=10)
        ttk.Button(bar, text="✕", width=3, command=self._find_close).pack(side=tk.RIGHT)
        self.log_text.tag_configure("found", background="#fff59d", foreground="black")
        self.log_text.tag_configure("found_now", background="#ffb74d", foreground="black")
        self._find_var.trace_add("write", lambda *a: self._find_refresh())
        self._find_entry.bind("<Return>", lambda e: self._find_step(1))
        self._find_entry.bind("<Shift-Return>", lambda e: self._find_step(-1))
        self._find_entry.bind("<Escape>", self._find_close)
        for key in ("<Control-f>", "<Control-F>"):
            self.root.bind(key, self._find_open)

    def _setup_shortcuts(self):
        """F5: Check Files; Ctrl+Enter: Start Processing. Main window only (a question
        box keeps its own keys), and only when that button can be clicked."""
        def press(button):
            if str(button.cget("state")) != "disabled":
                button.invoke()
            return "break"
        self.root.bind("<F5>", lambda e: press(self.check_btn))
        self.root.bind("<Control-Return>", lambda e: press(self.start_btn))
        self._hover_tip(self.check_btn, lambda: "Shortcut: F5")
        self._hover_tip(self.start_btn, lambda: "Shortcut: Ctrl+Enter")

    def _find_open(self, event=None):
        self._find_bar.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=(6, 0))
        self._find_entry.focus_set()
        self._find_entry.select_range(0, tk.END)
        self._find_refresh()
        return "break"

    def _find_close(self, event=None):
        for tag in ("found", "found_now"):
            self.log_text.tag_remove(tag, "1.0", tk.END)
        self._find_hits, self._find_at = [], -1
        self._find_bar.grid_remove()
        self.log_text.focus_set()
        return "break"

    def _find_search(self):
        """Mark every match; returns where each starts (at most 5000)."""
        t, q = self.log_text, self._find_var.get()
        for tag in ("found", "found_now"):
            t.tag_remove(tag, "1.0", tk.END)
        hits = []
        if q:
            at = "1.0"
            while len(hits) < 5000:
                pos = t.search(q, at, stopindex=tk.END, nocase=True)
                if not pos:
                    break
                end = f"{pos}+{len(q)}c"
                t.tag_add("found", pos, end)
                hits.append(pos)
                at = end
        # Above the run banners' and colours' own looks.
        t.tag_raise("found")
        t.tag_raise("found_now")
        return hits

    def _find_refresh(self):
        """The text to find changed: mark it again and show the newest match."""
        self._find_hits = self._find_search()
        self._find_at = len(self._find_hits) - 1
        self._find_show()

    def _find_step(self, step):
        """Next (1) or previous (-1) match. Searched again first: the log keeps
        growing while the bar is open."""
        current = self._find_hits[self._find_at] if 0 <= self._find_at < len(self._find_hits) else None
        self._find_hits = self._find_search()
        if not self._find_hits:
            self._find_at = -1
        elif current in self._find_hits:
            self._find_at = (self._find_hits.index(current) + step) % len(self._find_hits)
        else:
            self._find_at = (len(self._find_hits) - 1) if step < 0 else 0
        self._find_show()
        return "break"

    def _find_show(self):
        t, q = self.log_text, self._find_var.get()
        t.tag_remove("found_now", "1.0", tk.END)
        if not q:
            self._find_count.config(text="")
        elif not self._find_hits:
            self._find_count.config(text="no match")
        else:
            pos = self._find_hits[self._find_at]
            t.tag_add("found_now", pos, f"{pos}+{len(q)}c")
            t.see(pos)
            more = "+" if len(self._find_hits) >= 5000 else ""
            self._find_count.config(text=f"{self._find_at + 1} of {len(self._find_hits)}{more}")

    # The troubleshooting guide is being rewritten: most problems are now caught
    # by the program itself (Check Files, the SIS check, retries, the results
    # window), so the old guide no longer applied.
    _TROUBLESHOOTING_SIGN = r"""
  ________________________________________________________
 |//////\\\\\\//////\\\\\\//////\\\\\\//////\\\\\\//////\\|
 |________________________________________________________|
     ||                                              ||
     ||        T R O U B L E S H O O T I N G         ||
     ||                  G U I D E                   ||
     ||                                              ||
     ||   - - - - -   in construction   - - - - -    ||
     ||                                              ||
     ||   ////////////////////////////////////////   ||
     ||                                              ||
    _||_                                            _||_
  --------------------------------------------------------
"""

    def show_troubleshooting(self):
        """The troubleshooting guide: in construction for now."""
        win = tk.Toplevel(self.root)
        win.title("Troubleshooting Guide")
        win.resizable(False, False)
        win.transient(self.root)
        sign = self._TROUBLESHOOTING_SIGN.strip("\n").split("\n")
        text = tk.Text(win, font=("Consolas", 11), width=max(len(l) for l in sign) + 2,
                       height=len(sign) + 4, borderwidth=0, padx=12, pady=10,
                       background=win.cget("background"))
        text.pack(padx=10, pady=(10, 0))
        text.insert("end", "\n".join(sign) + "\n\n")
        text.insert("end", "In the meantime: if a name, MRN or date was read wrong,\n"
                           "click Copy OCR Debug and paste it into the chat.", "note")
        text.tag_configure("note", justify="center", font=("Segoe UI", 10))
        text.configure(state="disabled")
        ttk.Button(win, text="Close", command=win.destroy).pack(pady=10)
        win.bind("<Escape>", lambda e: win.destroy())
        win.focus_force()          # so Escape works without clicking the window first
        self._troubleshooting_window = win
    
    # ------------------------------------------------------------------ #
    #  Log + main-thread UI pump                                          #
    # ------------------------------------------------------------------ #

    _LOG_MAX_LINES = 20000   # trim the on-screen log past this (the file keeps everything)

    @staticmethod
    def _log_tag(message):
        """Pick a colour for a log line from the markers already used in messages."""
        if message.startswith("▌"):
            if "CHECK FILES" in message:
                return "check"
            run = re.search(r"\bRUN (\d+)\b", message)
            return f"run{int(run.group(1)) % 4}" if run else "check"
        if "✗" in message or "ERROR" in message or "CRITICAL" in message:
            return "err"
        if "⚠" in message or "WARNING" in message:
            return "warn"
        if "✓" in message:
            return "ok"
        if "↷" in message:
            return "skip"
        stripped = message.strip()
        if stripped.startswith(("PATIENT ", "--- File ", "RETRY PHASE", "AUTOMATIC RETRY", "PROCESSING COMPLETE",
                                "PATH PROCESSING COMPLETE", "TEST MODE",
                                "Medical Records Upload is ready")):
            return "head"
        return None

    _RUN_COLOURS = ("#1f4e79", "#6a1b9a", "#00695c", "#8d4004")   # blue, purple, teal, brown

    def _log_banner(self, text):
        """One coloured bar in the log (see _log_tag), wide enough to stand out."""
        self.log("▌ " + text.ljust(76))

    def _next_run(self):
        """Number this run (1, 2, 3, ... since the program started)."""
        self._run_number = getattr(self, "_run_number", 0) + 1
        return self._run_number

    def _on_main_thread(self):
        return threading.current_thread() is self._main_thread

    def _held_log(self):
        """Per-thread holder for log lines (see CheckFilesMixin._scan_one)."""
        return self.__dict__.setdefault("_log_hold", threading.local())

    def _hover_tip(self, widget, get_text, delay=500):
        """A small note beside `widget` while the mouse rests on it. get_text() is
        asked each time (the note follows the latest state); '' shows nothing."""
        state = {"job": None, "win": None}
        def hide(_e=None):
            if state["job"]:
                widget.after_cancel(state["job"]); state["job"] = None
            if state["win"]:
                state["win"].destroy(); state["win"] = None
        def show():
            state["job"] = None
            try:
                text = get_text()
            except Exception:
                text = ""
            if not text or not widget.winfo_ismapped():
                return
            win = tk.Toplevel(widget)
            win.wm_overrideredirect(True)
            win.attributes("-topmost", True)
            tk.Label(win, text=text, justify=tk.LEFT, background="#ffffe0", relief=tk.SOLID,
                     borderwidth=1, padx=6, pady=4).pack()
            win.geometry(f"+{widget.winfo_rootx()}+{widget.winfo_rooty() + widget.winfo_height() + 4}")
            state["win"] = win
        def enter(_e=None):
            hide()
            state["job"] = widget.after(delay, show)
        widget.bind("<Enter>", enter, add="+")
        widget.bind("<Leave>", hide, add="+")
        widget.bind("<ButtonPress>", hide, add="+")
        return state

    def _log_file_only(self, text):
        """Full details (a traceback) for the log FILE only: the window's log keeps
        the short 'Where:' lines."""
        try:
            with self.__dict__.setdefault("_log_lock", threading.Lock()):
                self._log_file.write(text if text.endswith("\n") else text + "\n")
                self._log_file.flush()
        except Exception:
            pass

    def log(self, message):
        """Write a line to the log file and the on-screen log. Safe from any thread:
        worker threads queue the line, and the main thread adds it in a batch."""
        held = getattr(self._held_log(), "lines", None)
        if held is not None:        # a Check Files reading thread: kept until its file is shown
            held.append(message)
            return
        now = time.time()
        timestamp = time.strftime("%H:%M:%S", time.localtime(now))
        formatted = f"[{timestamp}] {message}\n"
        try:
            # The log FILE gets milliseconds so step timings can be measured.
            # Several threads log at once (Check Files readers, the run, the
            # main window): one at a time, so lines never run into each other.
            with self.__dict__.setdefault("_log_lock", threading.Lock()):
                self._log_file.write(f"[{timestamp}.{int(now * 1000) % 1000:03d}] {message}\n")
                self._log_file.flush()
        except Exception:
            pass
        timing = getattr(self, "_timing", None)
        if timing is not None:
            timing.append((now, str(message)))
        item = (formatted, self._log_tag(str(message)))
        if self._on_main_thread():
            # Keep order with anything a worker queued, then show it right away
            # (open_browser logs on the main thread while Chrome starts).
            self._flush_log_queue(extra=[item])
            try:
                self.root.update_idletasks()
            except tk.TclError:
                pass
        else:
            self._log_q.put(item)

    # ------------------------------------------------------------------ #
    #  Step timing — where does a run's time go?                          #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _timing_label(message):
        """Group log lines into steps: 'Step 3: ... MRN 12345' -> 'Step 3',
        '→ Clicking 'Done'...' -> '→ Clicking 'Done''. Digits become #."""
        t = " ".join(str(message).split())
        m = re.match(r"(Steps? [0-9]+[a-z]?(?:-[0-9]+)?)\b", t)
        if m:
            return m.group(1)
        t = t.split("...")[0]
        t = re.split(r":\s", t, maxsplit=1)[0] if not t.startswith("Close case") else t
        t = re.sub(r"\d+", "#", t)
        return t[:60] or "(blank line)"

    def _timing_begin(self):
        """Start recording log-line times for this run."""
        self._timing = []

    def _timing_report(self):
        """Write 'where the time went' for this run to the log FILE: each log
        line owns the time until the next line. Gaps over 2 minutes are almost
        always waiting for the user and are listed separately."""
        timing, self._timing = getattr(self, "_timing", None), None
        if not timing or len(timing) < 2:
            return
        totals, counts = {}, {}
        waiting = 0.0
        for (t0, msg), (t1, _) in zip(timing, timing[1:]):
            dt = t1 - t0
            if dt > 120:
                waiting += dt
                continue
            lab = self._timing_label(msg)
            totals[lab] = totals.get(lab, 0.0) + dt
            counts[lab] = counts.get(lab, 0) + 1
        busy = sum(totals.values())
        out = [f"STEP TIMINGS (busy {busy:.0f}s"
               + (f", plus {waiting:.0f}s waiting for input" if waiting else "") + "):"]
        for lab, sec in sorted(totals.items(), key=lambda kv: -kv[1])[:25]:
            out.append(f"  {sec:7.1f}s {100 * sec / max(busy, 0.001):5.1f}%  n={counts[lab]:<4d}"
                       f" avg {sec / counts[lab]:5.2f}s  {lab}")
        try:
            stamp = time.strftime("%H:%M:%S")
            with self.__dict__.setdefault("_log_lock", threading.Lock()):
                self._log_file.write("".join(f"[{stamp}] {line}\n" for line in out))
                self._log_file.flush()
        except Exception:
            pass
        self.log("Step timings for this run were written to the log file (logs folder).")

    def _flush_log_queue(self, extra=()):
        """Main thread: insert all queued log lines in one go."""
        items = []
        try:
            while True:
                items.append(self._log_q.get_nowait())
        except queue.Empty:
            pass
        items.extend(extra)
        if not items:
            return
        try:
            # Only follow new lines if the user is already at the bottom, so
            # scrolling up to read an error isn't yanked back down.
            at_bottom = self.log_text.yview()[1] >= 0.999
            for text, tag in items:
                if tag:
                    self.log_text.insert(tk.END, text, tag)
                else:
                    self.log_text.insert(tk.END, text)
            lines = int(self.log_text.index('end-1c').split('.')[0])
            if lines > self._LOG_MAX_LINES:
                self.log_text.delete('1.0', f"{lines - self._LOG_MAX_LINES + 1}.0")
            if at_bottom:
                self.log_text.see(tk.END)
        except tk.TclError:
            pass   # window is closing

    def _ui(self, fn, *args, **kwargs):
        """Run fn on the Tk main thread. From a worker it is queued and runs
        within ~0.1 s; on the main thread it runs immediately."""
        if self._on_main_thread():
            return fn(*args, **kwargs)
        self._ui_q.put((fn, args, kwargs))

    def _ui_wait(self, fn, *args, **kwargs):
        """Like _ui, but the worker waits for fn's return value (Yes/No pop-ups)."""
        if self._on_main_thread():
            return fn(*args, **kwargs)
        done = threading.Event()
        box = {}
        def run():
            try:
                box["value"] = fn(*args, **kwargs)
            except Exception as e:
                box["error"] = e
            finally:
                done.set()
        self._ui_q.put((run, (), {}))
        done.wait()
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def _pump_ui(self):
        """Main thread, every 100 ms: show queued log lines, then run queued UI calls.
        The next pass is booked first: a call that opens a box (it waits for you)
        doesn't hold up the log and the other calls meanwhile."""
        try:
            self.root.after(100, self._pump_ui)
        except tk.TclError:
            return     # window destroyed
        depth = self.__dict__.get("_pump_depth", 0)
        if depth >= 3:
            return     # boxes open inside boxes: wait for one to close
        self._pump_depth = depth + 1
        try:
            self._flush_log_queue()
            for _ in range(200):
                try:
                    fn, args, kwargs = self._ui_q.get_nowait()
                except queue.Empty:
                    break
                try:
                    fn(*args, **kwargs)
                except Exception as e:
                    try:
                        self._log_file_only(f"UI update failed ({getattr(fn, '__name__', fn)}): "
                                            f"{short_error(e)}\n" + traceback.format_exc())
                    except Exception:
                        pass
                self._flush_log_queue()
        finally:
            self._pump_depth = depth

    def _set_title_progress(self, text=None):
        """Show run progress in the window title so it's visible from the taskbar,
        and as the fill of the program's taskbar button."""
        self.root.title(f"{text} – {self._base_title}" if text else self._base_title)
        t = text or ""
        m = re.fullmatch(r"(\d+)/(\d+)", t)
        if m:                                    # patient 3 of 20: two done
            self._taskbar_progress("normal", int(m[1]) - 1, int(m[2]))
        elif not t:
            self._taskbar_progress("none")
        elif t.startswith("Finished ✓"):
            self._taskbar_progress("normal", 1, 1)
        elif t.startswith("Finished"):
            self._taskbar_progress("error", 1, 1)      # red: files need a look
        elif t.startswith("Stopped") or "input needed" in t or "Sign in" in t:
            self._taskbar_progress("paused")           # yellow: waiting for you
        else:
            self._taskbar_progress("busy")             # Starting, Retrying …

    # ITaskbarList3 progress states
    _TASKBAR_STATES = {"none": 0, "busy": 1, "normal": 2, "error": 4, "paused": 8}

    def _taskbar_progress(self, state, done=None, total=None):
        """Main thread. The taskbar button's fill (Windows 7 and later), through the
        ITaskbarList3 COM interface called with ctypes. Anything going wrong just
        leaves the button plain: it is only a hint, the window shows the same."""
        self._taskbar_state = (state, done, total)
        if os.name != "nt" or self.__dict__.get("_taskbar_failed"):
            return
        try:
            tb = self.__dict__.get("_taskbar_com")
            if tb is None:
                import uuid
                class GUID(ctypes.Structure):
                    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD),
                                ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]
                guid = lambda g: GUID.from_buffer_copy(uuid.UUID(g).bytes_le)
                ole32 = ctypes.windll.ole32
                ole32.CoInitialize(None)          # already done (or another mode): fine
                ptr = ctypes.c_void_p()
                hr = ole32.CoCreateInstance(
                    ctypes.byref(guid("56FDF344-FD6D-11d0-958A-006097C9A090")),   # TaskbarList
                    None, 1, ctypes.byref(guid("ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf")),  # ITaskbarList3
                    ctypes.byref(ptr))
                if hr != 0 or not ptr.value:
                    raise OSError(f"CoCreateInstance {hr:#x}")
                vtable = ctypes.cast(ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0],
                                     ctypes.POINTER(ctypes.c_void_p))
                fn = lambda i, *args: ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *args)(vtable[i])
                fn(3)(ptr)                                            # HrInit
                tb = self._taskbar_com = (
                    ptr, fn(9, wintypes.HWND, ctypes.c_ulonglong, ctypes.c_ulonglong),  # SetProgressValue
                    fn(10, wintypes.HWND, ctypes.c_int))                                # SetProgressState
            ptr, set_value, set_state = tb
            hwnd = int(self.root.wm_frame(), 16)
            hr = set_state(ptr, hwnd, self._TASKBAR_STATES[state])
            if not hr and total:
                hr = set_value(ptr, hwnd, max(0, min(done or 0, total)), total)
            if hr:
                raise OSError(f"taskbar call {hr & 0xFFFFFFFF:#x}")
        except Exception as e:
            self._taskbar_failed = True
            try:
                self._log_file_only(f"Taskbar progress not shown: {short_error(e)}")
            except Exception:
                pass

    def _get_attention(self, win=None, sound=True):
        """Bring a window to the front, beep, and flash its taskbar button until
        the user looks at it. Used when input is needed and when a run finishes."""
        win = win or self.root
        try:
            if self.root.state() == 'iconic':
                self.root.deiconify()
            win.lift()
            win.attributes('-topmost', True)
            def _untop(w=win):
                try:
                    if w.winfo_exists():
                        w.attributes('-topmost', False)
                except tk.TclError:
                    pass
            self.root.after(400, _untop)
            win.focus_force()
        except tk.TclError:
            pass
        if sound and winsound:
            try:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass
        if os.name == 'nt':
            try:
                class FLASHWINFO(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND),
                                ("dwFlags", wintypes.DWORD), ("uCount", wintypes.UINT),
                                ("dwTimeout", wintypes.DWORD)]
                win.update_idletasks()
                hwnd = int(win.wm_frame(), 16)
                FLASHW_ALL, FLASHW_TIMERNOFG = 0x03, 0x0C
                info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd,
                                  FLASHW_ALL | FLASHW_TIMERNOFG, 0, 0)
                ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
            except Exception:
                pass

    def _toggle_settings(self, show=None):
        """Open or close the Settings window (SIS URL, Tesseract path, Test Mode,
        pause, SIS check, Troubleshooting Guide). It opens beside the main window."""
        show = (not self._settings_visible) if show is None else show
        self._settings_visible = show
        win = self._settings_win
        if show:
            try:
                self.root.update_idletasks()
                x = self.root.winfo_rootx() + 40
                y = self.root.winfo_rooty() + 40
                win.geometry(f"+{x}+{y}")
            except tk.TclError:
                pass
            win.deiconify()
            win.lift()
            win.focus_force()
        else:
            win.withdraw()
        self._refresh_settings_button()

    def _refresh_settings_button(self):
        """Settings button and the Test Mode warning beside it."""
        self.settings_toggle_btn.config(text="⚙ Settings (open)" if self._settings_visible else "⚙ Settings")
        self.test_mode_label.config(
            text="⚠ Test Mode is ON: one patient or file only" if self.test_mode.get() else "")

    _COUNT_STYLE = {   # key: (symbol, word, colour when not zero)
        "uploaded": ("✓", "uploaded", "#1a7f37"),
        "failed":   ("✗", "failed", "#c62828"),
        "skipped":  ("↷", "skipped", "#555555"),
    }

    def _show_counts(self, uploaded=0, failed=0, skipped=0):
        """Main thread: the live counts under the progress bar. Zero counts are pale."""
        values = {"uploaded": uploaded, "failed": failed, "skipped": skipped}
        for key, (symbol, word, colour) in self._COUNT_STYLE.items():
            n = values[key]
            self._count_labels[key].config(text=f"{symbol} {n} {word}",
                                           foreground=colour if n else "#a8a8a8")
        self._counts_frame.grid()

    # Start / Stop colours: green Start and red Stop when they can be used, grey when not
    _START_COLOURS = ("#1a7f37", "#15692d")   # normal, pressed
    _STOP_COLOURS = ("#c62828", "#a31f1f")
    _OFF_COLOURS = ("#d6d6d6", "#d6d6d6")

    def _paint_run_buttons(self):
        for btn, (bg, active) in ((self.start_btn, self._START_COLOURS), (self.stop_btn, self._STOP_COLOURS)):
            on = str(btn["state"]) == "normal"
            bg, active = (bg, active) if on else self._OFF_COLOURS
            btn.config(background=bg, activebackground=active, foreground="white",
                       activeforeground="white", disabledforeground="#8a8a8a",
                       cursor="hand2" if on else "arrow")

    def _confirm_clear_history(self):
        """Clear History, after saying what it does. It can't be undone."""
        if self.__dict__.get("_run_active") or self.__dict__.get("_checking"):
            messagebox.showinfo("Clear History", "Wait until the run or Check Files has finished: "
                                "it is saving to this history.", parent=self.root)
            return
        n = len(getattr(self, "_processed_files", ()) or ())
        memo = len(self._check_memory())
        if not n and not memo:
            messagebox.showinfo("Clear History", "The history is already empty.", parent=self.root)
            return
        if messagebox.askyesno(
                "Clear History",
                f"Forget the {n} file(s) already uploaded?\n\n"
                "The next run would try to upload them again (files already attached in SIS "
                "are still skipped by the duplicate check).\n\n"
                + (f"What Check Files found for {memo} scan(s) is forgotten too (MRNs, names, "
                   "dates, what you typed, the SIS checks): the next Check Files reads every "
                   "scan and asks again.\n\n" if memo else "")
                + "Cases runs couldn't close are "
                "not forgotten: Close Unclosed Cases still lists all of them.\n\nA copy of the "
                "history is kept in app/data, so it can be put back if this was a mistake.",
                icon="warning", default="no", parent=self.root):
            if self.clear_processed_history() is None:
                messagebox.showerror("Clear History", "The history could not be cleared (the "
                                     "file may be open in another program). Nothing was "
                                     "changed; see the log.", parent=self.root)

    def _show_run_results(self, mode, time_str, counts, rows, stopped, note="",
                          not_reached=0, unit="patient"):
        """End-of-run window: the counts, plus every file that needs a look,
        each one openable. rows = (result, filename, who, detail, full_path)."""
        state = "stopped" if stopped else "finished"
        if stopped:
            title = f"Stopped – {not_reached} not reached"
            if rows:
                title += f", {len(rows)} need attention"
        else:
            title = f"Finished – {len(rows)} need attention" if rows else "Finished ✓"
        self._set_title_progress(title)
        win = tk.Toplevel(self.root)
        win.title(f"{mode} run {state}")
        win.geometry("900x430" if rows else "520x240")
        win.minsize(420, 200)

        head = ttk.Frame(win, padding=(12, 10, 12, 4))
        head.pack(fill=tk.X)
        ttk.Label(head, text=f"{mode} run {state} in {time_str}",
                  font=("Segoe UI", 11, "bold")).pack(anchor=tk.W)
        if note:
            ttk.Label(head, text=note, foreground="#b26a00").pack(anchor=tk.W, pady=(2, 0))
        if stopped and not_reached:
            plural = f"{unit} was" if not_reached == 1 else f"{unit}s were"
            ttk.Label(head, text=f"⚠ Stopped before {not_reached} {plural} reached. Click Start "
                                 f"again to continue — finished ones are skipped automatically.",
                      foreground="#b26a00", wraplength=480).pack(anchor=tk.W, pady=(4, 0))
        shown = [f"{k}: {v}" for k, v in counts if v or k in ("Successful", "Failed")]
        ttk.Label(head, text="   ·   ".join(shown)).pack(anchor=tk.W, pady=(4, 0))

        paths = {}
        tree = None
        if rows:
            ttk.Label(head, text="These need a look. Double-click a row (or select it and click "
                                 "Open PDF) to open the scan:").pack(anchor=tk.W, pady=(8, 0))
            body = ttk.Frame(win, padding=(12, 4, 12, 0))
            body.pack(fill=tk.BOTH, expand=True)
            cols = ("result", "file", "who", "detail")
            tree = ttk.Treeview(body, columns=cols, show="headings", selectmode="browse")
            for col, title, width, stretch in (("result", "Result", 130, False),
                                               ("file", "File", 230, False),
                                               ("who", "Patient", 170, False),
                                               ("detail", "Details", 330, True)):
                tree.heading(col, text=title, anchor=tk.W)
                tree.column(col, width=width, stretch=stretch, anchor=tk.W)
            sb = ttk.Scrollbar(body, orient=tk.VERTICAL, command=tree.yview)
            tree.configure(yscrollcommand=sb.set)
            tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            sb.pack(side=tk.RIGHT, fill=tk.Y)
            tree.tag_configure("err",  foreground="#c62828")
            tree.tag_configure("warn", foreground="#b26a00")
            tree.tag_configure("skip", foreground="#777777")
            tag_for = {"Upload failed": "err", "No MRN": "err", "No name / DOB": "err",
                       "Case not closed": "warn", "Incomplete profile": "warn", "Check case": "warn",
                       "Check chart": "warn", "Skipped by you": "skip", "Left out": "skip"}
            for result, fn, who, detail, path in rows:
                detail = " ".join(str(detail or "").split())
                iid = tree.insert("", tk.END, values=(result, fn, who, detail),
                                  tags=(tag_for.get(result, ""),))
                paths[iid] = path
        elif not stopped:
            ttk.Label(head, text="✓ Nothing needs attention.", foreground="#1a7f37",
                      font=("Segoe UI", 11, "bold")).pack(anchor=tk.W, pady=(10, 0))

        def open_selected(event=None):
            if not tree:
                return
            sel = tree.selection() or ((tree.identify_row(event.y),) if event else ())
            path = paths.get(sel[0]) if sel and sel[0] else None
            if not path:
                return
            if os.path.isfile(path):
                self._open_pdf_in_chrome(path)
            else:
                messagebox.showwarning("Open PDF", f"File not found:\n{path}", parent=win)

        btns = ttk.Frame(win, padding=10)
        btns.pack(fill=tk.X)
        if rows:
            ttk.Button(btns, text="Open PDF", command=open_selected).pack(side=tk.LEFT)
            tree.bind("<Double-1>", open_selected)
            tree.bind("<Return>", lambda e: open_selected())
            # The selected row's patient, opened in the program's Chrome.
            searches = {iid: self._row_search(tree.set(iid, "who")) for iid in tree.get_children()}
            if any(searches.values()):
                def show_selected():
                    sel = tree.selection()
                    search = searches.get(sel[0]) if sel else None
                    if not search:
                        messagebox.showinfo("Show in SIS", "Select a row with an MRN or a search "
                                            "first.", parent=win)
                        return
                    self._show_in_sis(search, parent=win)
                ttk.Button(btns, text="Show in SIS", command=show_selected).pack(side=tk.LEFT,
                                                                                padx=(6, 0))
        # Every MRN in the list (once each), comma-separated, to look them up in SIS.
        mrns = self._failed_mrns(rows)
        if mrns:
            def copy_mrns():
                win.clipboard_clear()
                win.clipboard_append(", ".join(mrns))
                copy_btn.config(text=f"Copied {len(mrns)} MRN(s) ✓")
                win.after(2500, lambda: copy_btn.winfo_exists()
                          and copy_btn.config(text=copy_text))
            copy_text = f"Copy MRNs ({len(mrns)})"
            copy_btn = ttk.Button(btns, text=copy_text, command=copy_mrns)
            copy_btn.pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(btns, text="Close", command=win.destroy).pack(side=tk.RIGHT)
        # Cases this run left open: close them from here (same checklist as the button).
        open_cases = len(self._load_unclosed()) if mode == "Records" else 0
        if open_cases:
            def close_cases():
                win.destroy()
                self._close_unclosed_cases()
            ttk.Button(btns, text=f"Close Unclosed Cases ({open_cases})…",
                       command=close_cases).pack(side=tk.RIGHT, padx=(0, 6))
        win.bind("<Escape>", lambda e: win.destroy())
        self._get_attention(win)

    @staticmethod
    def _row_search(who):
        """What to search SIS for, from a results row's Patient column:
        'MRN 12345' / 'Patient 3 · MRN 12345' -> '12345', 'Search: Doe, Jane
        01/02/1950' -> that search. None when the row names no one."""
        who = str(who or "").strip()
        m = re.search(r"\bMRN\s+(\S+)", who)
        if m:
            return m.group(1)
        m = re.match(r"Search:\s*(.+)$", who)
        return m.group(1).strip() if m and m.group(1).strip() else None

    @staticmethod
    def _failed_mrns(rows):
        """The MRNs of the run results' rows, in order, each once. Records rows read
        'MRN 12345' (or 'Patient 3 · MRN 12345'); a Pathology row's search counts when
        it is a chart number. Rows you skipped on purpose are left out."""
        out = []
        for result, _fn, who, _detail, _path in rows or ():
            if result == "Skipped by you":
                continue
            who = str(who or "")
            m = re.search(r"\bMRN\s+(\S+)", who) or re.fullmatch(r"Search:\s*(\d{4,})", who.strip())
            if m and m.group(1) not in out:
                out.append(m.group(1))
        return out

    def browse_tesseract(self):
        filename = filedialog.askopenfilename(
            title="Select Tesseract executable",
            filetypes=[("Executable files", "*.exe"), ("All files", "*.*")]
        )
        if filename:
            self.tesseract_entry.delete(0, tk.END)
            self.tesseract_entry.insert(0, filename)
    
    def browse_folder(self):
        if self.__dict__.get("_run_active") or self.__dict__.get("_checking"):
            return      # locked while busy (the button is greyed out; this is a backstop)
        # Start one level above the last folder used: each day's scans arrive
        # as a new sibling folder there.
        last = self.batch_folder or self._settings.get("batch_folder", "")
        start_dir = os.path.dirname(last) if last else ""
        folder = filedialog.askdirectory(title="Select folder with scanned PDFs",
                                         initialdir=start_dir if os.path.isdir(start_dir) else None)
        if folder:
            self._browsed = True        # your pick stays on mode switches until Check Files uses it
            self._select_batch_folder(folder)
            self._save_settings()

    def _select_batch_folder(self, folder, announce=True):
        """Make `folder` the batch folder and reset everything tied to the old one."""
        self.batch_folder = folder
        self._siblings_seen = self._sibling_names(folder)   # only folders added later may take over
        self._folder_sig = self._folder_signature(folder)    # scans added later are noticed
        self.folder_entry.config(state="normal")
        self.folder_entry.delete(0, tk.END)
        self.folder_entry.insert(0, folder)
        self.folder_entry.config(state="readonly")

        # Reset MRN cache whenever the folder changes
        self.mrn_cache = {}
        self.dob_cache = {}
        self.check_files_complete = False
        self.check_status_label.config(text="Pre-scan: not run", foreground="gray")

        # Count PDF files
        pdf_files = sorted([f for f in os.listdir(folder) if f.lower().endswith('.pdf')])
        if announce:
            self.log(f"Found {len(pdf_files)} PDF files in batch folder")
        else:
            self.log(f"Last batch folder reopened: {folder} ({len(pdf_files)} PDF files)")
        self._update_files_label()
        self._schedule_preread()
    
    def _update_mode_ui(self):
        """Show the auto-close checkbox only in Records mode; hide it in Pathology.
        Switching to Records ticks it (the usual choice); untick it for one run if
        needed. At startup the saved choice stands. A Check Files made for the
        other mode no longer counts."""
        checked = getattr(self, "_checked_for", None)
        if self.check_files_complete and checked and checked[0] != self.mode.get():
            self.check_files_complete = False
            self.check_status_label.config(text="Pre-scan: not run (mode changed)", foreground="gray")
        if self.batch_folder:
            self._schedule_preread()          # read this folder again for the new mode
        if self.mode.get() == "Pathology":
            self.auto_close_chk.pack_forget()
            self.close_cases_btn.pack_forget()
            self.auto_close_case.set(False)
        else:
            if not self.__dict__.get("_restoring_settings"):
                self.auto_close_case.set(True)
            self.close_cases_btn.pack_forget()      # so it comes back after the checkbox
            self.auto_close_chk.pack(side=tk.LEFT)
            self.close_cases_btn.pack(side=tk.LEFT, padx=(12, 0))

    def _update_files_label(self):
        """Refresh the 'Files found' label based on the current folder and mode."""
        if not self.batch_folder:
            return
        if not os.path.isdir(self.batch_folder):
            self.files_label.config(text="Folder not found (moved, or its drive is not connected)")
            return
        pdf_files = sorted([f for f in os.listdir(self.batch_folder) if f.lower().endswith('.pdf')])
        count = len(pdf_files)
        if self.mode.get() == "Pathology":
            patients = count
            already_done = sum(
                1 for f in pdf_files
                if os.path.join(self.batch_folder, f) in self._processed_files
            )
        else:
            patients = count // 3
            # In Records mode the first file of each group of 3 is what gets marked processed
            already_done = sum(
                1 for f in pdf_files[::3]
                if os.path.join(self.batch_folder, f) in self._processed_files
            )
        skip_str = f", {already_done} already processed" if already_done else ""
        self.files_label.config(text=f"Files found: {count} ({patients} patients{skip_str})")

    # ------------------------------------------------------------------ #
    #  Check Files — pre-scan all facesheets and build the MRN cache      #
    # ------------------------------------------------------------------ #

    def _test_mrn_dialog(self):
        """Open the manual MRN input dialog, then navigate to the patient's
        profile and open Attachments — without uploading anything."""
        mrn = self._ask_mrn_manually(
            filename="SAMPLE_facesheet_patient001.pdf",
            ocr_hint="Patient Name: John Doe  DOB: 01/01/1980  MRN: ?????  "
                     "Insurance: BCBS  Provider: Dr. Smith  Visit Date: 05/18/2026"
        )
        if not mrn:
            self.log("[TEST] MRN dialog was skipped / cancelled")
            return
        # It drives Chrome: never while a run, Check Files or Show in SIS does.
        if self.__dict__.get("_run_active") or self.__dict__.get("_checking"):
            messagebox.showinfo("Input Test", "Wait until the run or Check Files has finished.")
            return

        self.log(f"[TEST] MRN entered: {mrn} — navigating to patient profile...")

        if not self.driver:
            self.log("[TEST] No browser open — skipping navigation")
            return

        def _navigate():
            try:
                wait = WebDriverWait(self.driver, 15)

                search_box = self._click_search_box(wait)
                search_box.send_keys(Keys.CONTROL + 'a')
                search_box.send_keys(Keys.DELETE)
                search_box.send_keys(mrn)

                if not self._click_search_result(wait, mrn):
                    self.log("[TEST] Could not uniquely select that MRN")
                    return

                wait.until(EC.element_to_be_clickable((By.XPATH, "//div[@ng-click='CaseDetailsCtrl.attachmentsClick()']")))
                attachments_btn = self.driver.find_element(By.XPATH, "//div[@ng-click='CaseDetailsCtrl.attachmentsClick()']")
                attachments_btn.click()

                self.log(f"[TEST] Patient profile opened and Attachments section loaded for MRN {mrn}")
            except Exception as e:
                self.log(f"[TEST] Navigation failed: {e}")

        threading.Thread(target=_navigate, daemon=True).start()

    def _poll_mrn_requests(self):
        """Main thread: check for pending manual-input requests from the worker.
        Handles both Check Files and the post-batch retry phase."""
        try:
            msg = self._mrn_request_q.get_nowait()
        except queue.Empty:
            msg = None
        try:
            if msg is not None:
                filename, full_path, ocr_hint = msg[0], msg[1], msg[2]
                prefill      = msg[3] if len(msg) > 3 else ""
                dialog_title = msg[4] if len(msg) > 4 else None
                try:
                    if self.mode.get() == "Pathology":
                        result = self._ask_search_string_manually(filename, ocr_hint,
                                                                  full_path=full_path,
                                                                  prefill=prefill,
                                                                  dialog_title=dialog_title,
                                                                  alert=True)
                    else:
                        result = self._ask_mrn_manually(filename, ocr_hint,
                                                        full_path=full_path,
                                                        prefill=prefill,
                                                        dialog_title=dialog_title,
                                                        alert=True)
                except Exception as e:
                    # Never leave the worker waiting forever (that would lock
                    # Start until the app is restarted): treat it as Stop.
                    self.log(f"ERROR: input dialog failed ({e}) — stopping the run")
                    result = "__STOP__"
                self._mrn_response_q.put(result)
        finally:
            # Keep polling as long as any phase (Check Files or retry) needs dialogs
            if self._dialog_polling_active:
                self.root.after(100, self._poll_mrn_requests)

    def _ask_user_from_worker(self, filename, full_path, hint, prefill="", dialog_title=None):
        """Worker thread: show the manual-input dialog on the main thread and wait.
        Returns the typed value, None for Skip, or "__STOP__" for Stop."""
        started_here = not self._dialog_polling_active
        if started_here:
            self._dialog_polling_active = True
            self._ui(self.root.after, 100, self._poll_mrn_requests)
        try:
            self._mrn_request_q.put((filename, full_path, hint, prefill, dialog_title))
            return self._mrn_response_q.get()
        finally:
            if started_here:
                self._dialog_polling_active = False

    def _ask_mrn_manually(self, filename, ocr_hint, full_path=None, prefill="", dialog_title="MRN Not Found", alert=False):
        """Show a modal dialog asking the user to type the MRN for a failed file.
        Returns the entered MRN string, or None if the user skips.
        full_path: absolute path to the PDF — enables the Open File button.
        prefill: pre-populate the entry (used during retry phase).
        dialog_title: window title; if it contains 'Retry', OK button becomes 'Retry'."""

        dialog = tk.Toplevel(self.root)
        dialog.title(dialog_title or "MRN Not Found")
        # The top of the scan, where the patient's details are, so they can be read
        # here instead of opening the PDF in Chrome.
        # On a short screen the picture gets only what the text, entry and buttons
        # leave, so the buttons are never cut off; too little room: no picture.
        tall = min(860, self.root.winfo_screenheight() - 80)
        room = tall - self._QUESTION_ROOM
        preview = self._scan_preview(full_path, max_height=room) if full_path and room >= 160 else None
        dialog.geometry(f"780x{tall}" if preview else "620x480")
        dialog.resizable(True, True)
        dialog.grab_set()

        ttk.Label(dialog, text="Could not extract MRN from:", font=('TkDefaultFont', 9)).pack(pady=(12, 0))

        file_frame = ttk.Frame(dialog)
        file_frame.pack(fill=tk.X, padx=10)
        ttk.Label(file_frame, text=filename, font=('TkDefaultFont', 9, 'bold')).pack(side=tk.LEFT)
        if full_path and os.path.isfile(full_path):
            ttk.Button(file_frame, text="Open File",
                       command=lambda: self._open_pdf_in_chrome(full_path)).pack(side=tk.LEFT, padx=(10, 0))

        if preview:
            dialog._preview = preview          # Tk shows nothing if the image is not kept
            ttk.Label(dialog, text="Top of the scan:").pack(pady=(8, 2))
            tk.Label(dialog, image=preview, borderwidth=1, relief="solid").pack(padx=10)

        if ocr_hint:
            ttk.Label(dialog, text="OCR text (raw):").pack(pady=(10, 2))
            hint_box = scrolledtext.ScrolledText(dialog, height=5 if preview else 10, width=72,
                                                 wrap=tk.WORD, font=('Courier', 8))
            hint_box.pack(padx=10, fill=tk.BOTH, expand=True)
            hint_box.insert('1.0', ocr_hint)
            hint_box.configure(state='disabled')

        ttk.Label(dialog, text="Enter MRN number (leave blank to skip this patient):").pack(pady=(8, 2))
        mrn_var = tk.StringVar()
        entry = ttk.Entry(dialog, textvariable=mrn_var, width=20, font=('TkDefaultFont', 11))
        entry.pack()
        if prefill:
            entry.insert(0, prefill)
            entry.select_range(0, tk.END)
        entry.focus_set()

        result = [None]
        validation_label = ttk.Label(dialog, text="", foreground="red")
        validation_label.pack()

        def on_ok(event=None):
            val = self._clean_typed_mrn(mrn_var.get())
            if val and not re.fullmatch(r'\d{5}', val):
                validation_label.config(text="MRN must be exactly 5 digits")
                if not messagebox.askyesno(
                    "Override Validation",
                    f"'{val}' is not a 5-digit MRN.\nUse it anyway for this patient?",
                    parent=dialog
                ):
                    return
            result[0] = val if val else None
            dialog.destroy()

        def on_skip():
            result[0] = None
            dialog.destroy()

        def on_stop():
            result[0] = "__STOP__"
            dialog.destroy()

        ok_label = "Retry" if dialog_title and "Retry" in dialog_title else "OK"
        btn_frame = ttk.Frame(dialog)
        btn_frame.pack(pady=8)
        ttk.Button(btn_frame, text=ok_label, width=10, command=on_ok).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Skip", width=10, command=on_skip).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Stop", width=10, command=on_stop).pack(side=tk.LEFT, padx=5)
        entry.bind('<Return>', on_ok)

        if alert:   # asked for by a running scan/upload: the user may be in another window
            self._get_attention(dialog)
            entry.focus_set()
        dialog.wait_window()
        return result[0]

    _QUESTION_ROOM = 430    # height a question box needs besides the scan picture

    def _scan_preview(self, path, top=0.42, width=740, max_height=None):
        """The top `top` of the scan's first page as a Tk image `width` pixels wide
        (narrower if it would be taller than max_height), or None (no file, no
        Poppler, or it can't be drawn). About 0.4 s."""
        try:
            from PIL import Image, ImageTk
            bin_dir = self.__dict__.get("_poppler_bin")
            pages = pdf2image.convert_from_path(
                path, dpi=110, first_page=1, last_page=1, grayscale=True,
                **({"poppler_path": bin_dir} if bin_dir else {}))
            if not pages:
                return None
            page = pages[0]
            part = page.crop((0, 0, page.width, int(page.height * top)))
            if max_height:
                width = min(width, int(max_height * part.width / part.height))
            height = max(1, int(part.height * width / part.width))
            return ImageTk.PhotoImage(part.resize((width, height), Image.LANCZOS))
        except Exception:
            return None

    @staticmethod
    def _clean_typed_mrn(text):
        """What was typed or pasted in the MRN box, as an MRN when it clearly is one:
        '12 345', '12-345' and 'MRN: 12345' all give '12345'. Anything else is
        returned as typed (trimmed), so the 'not 5 digits' question still comes up."""
        val = (text or "").strip()
        if re.fullmatch(r"\d{5}", val):
            return val
        joined = re.sub(r"[\s\-]", "", val)
        if re.fullmatch(r"\d{5}", joined):
            return joined
        runs = re.findall(r"\d+", val)
        if len(runs) == 1 and len(runs[0]) == 5 and re.fullmatch(r"(?i)\s*(mrn|#|no\.?)?\s*[:#]?\s*\d{5}\s*", val):
            return runs[0]
        return val

    @staticmethod
    def _clean_typed_search(text):
        """The Pathology search as typed, with its date written the way SIS's search
        wants it: 'Doe, Jane 1/2/1990' or '1-2-1990' -> '01/02/1990'. A 2-digit year
        is left alone (the century of a birth year can't be guessed safely)."""
        val = " ".join((text or "").split())
        def fix(m):
            mo, d = int(m.group(1)), int(m.group(2))
            if not (1 <= mo <= 12 and 1 <= d <= 31):
                return m.group(0)
            return f"{mo:02d}/{d:02d}/{m.group(3)}"
        return re.sub(r"(?<![\d/.-])(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?![\d/.-])", fix, val)

    def _run_eta_countdown(self, stop_event):
        """Background thread: ticks every second, counts down _eta_countdown_secs,
        and updates progress_var so the user sees a live per-second countdown."""
        while not stop_event.is_set():
            secs = self._eta_countdown_secs
            prefix = self._eta_prefix
            if prefix:
                if secs > 0:
                    mins, s = divmod(secs, 60)
                    hours, mins = divmod(mins, 60)
                    if hours:
                        eta_str = f"~{hours}h {mins}m {s}s remaining"
                    elif mins:
                        eta_str = f"~{mins}m {s}s remaining"
                    else:
                        eta_str = f"~{s}s remaining"
                    if not stop_event.is_set():
                        self._ui(self.progress_var.set, f"{prefix}  —  {eta_str}")
                    # Only if the run hasn't set a new estimate meanwhile.
                    if self._eta_countdown_secs == secs:
                        self._eta_countdown_secs = secs - 1
                elif not stop_event.is_set():
                    self._ui(self.progress_var.set, prefix)
            time.sleep(1)

    def _ask_search_string_manually(self, filename, ocr_hint, full_path=None, prefill="", dialog_title="Name / DOB Not Found", alert=False):
        """Show a dialog asking user to enter the full search string when OCR fails.
        Expected format: Lastname, Firstname MM/DD/YYYY
        full_path: absolute path to the PDF — enables the Open File button.
        prefill: pre-populate the entry (used during retry phase).
        dialog_title: window title; if it contains 'Retry', OK button becomes 'Retry'."""
        dialog = tk.Toplevel(self.root)
        dialog.title(dialog_title or "Name / DOB Not Found")
        # The top of the scan, where the patient's details are, so they can be read
        # here instead of opening the PDF in Chrome.
        # On a short screen the picture gets only what the text, entry and buttons
        # leave, so the buttons are never cut off; too little room: no picture.
        tall = min(860, self.root.winfo_screenheight() - 80)
        room = tall - self._QUESTION_ROOM
        preview = self._scan_preview(full_path, max_height=room) if full_path and room >= 160 else None
        dialog.geometry(f"780x{tall}" if preview else "620x480")
        dialog.resizable(True, True)
        dialog.grab_set()

        ttk.Label(dialog, text="Could not extract name or DOB from:", font=('TkDefaultFont', 9)).pack(pady=(12, 0))

        file_frame = ttk.Frame(dialog)
        file_frame.pack(fill=tk.X, padx=10)
        ttk.Label(file_frame, text=filename, font=('TkDefaultFont', 9, 'bold')).pack(side=tk.LEFT)
        if full_path and os.path.isfile(full_path):
            ttk.Button(file_frame, text="Open File",
                       command=lambda: self._open_pdf_in_chrome(full_path)).pack(side=tk.LEFT, padx=(10, 0))

        if preview:
            dialog._preview = preview          # Tk shows nothing if the image is not kept
            ttk.Label(dialog, text="Top of the scan:").pack(pady=(8, 2))
            tk.Label(dialog, image=preview, borderwidth=1, relief="solid").pack(padx=10)

        if ocr_hint:
            ttk.Label(dialog, text="OCR text (raw):").pack(pady=(10, 2))
            hint_box = scrolledtext.ScrolledText(dialog, height=5 if preview else 10, width=72,
                                                 wrap=tk.WORD, font=('Courier', 8))
            hint_box.pack(padx=10, fill=tk.BOTH, expand=True)
            hint_box.insert('1.0', ocr_hint)
            hint_box.configure(state='disabled')

        ttk.Label(dialog, text="Enter a chart / patient ID, or Lastname, Firstname MM/DD/YYYY\nor leave blank to skip:").pack(pady=(10, 2))
        search_var = tk.StringVar()
        entry = ttk.Entry(dialog, textvariable=search_var, width=35, font=('TkDefaultFont', 11))
        entry.pack()
        if prefill:
            entry.insert(0, prefill)
            entry.select_range(0, tk.END)
        entry.focus_set()

        result = [None]
        validation_label = ttk.Label(dialog, text="", foreground="red")
        validation_label.pack()

        def on_ok(event=None):
            val = self._clean_typed_search(search_var.get())
            if val:
                if re.fullmatch(r"\d{4,7}", val):
                    result[0] = val
                    dialog.destroy()
                    return
                # Allow multi-word last/first names and initials
                if not re.match(r'^[A-Za-z][A-Za-z\s\-\'\.]*,\s*[A-Za-z][A-Za-z\s\-\'\.]*\s+\d{2}/\d{2}/\d{4}$', val):
                    validation_label.config(text="Use a chart number, or Lastname, Firstname MM/DD/YYYY")
                    if not messagebox.askyesno(
                        "Override Validation",
                        f"'{val}' doesn't match the expected format.\nUse it anyway for this patient?",
                        parent=dialog
                    ):
                        return
            result[0] = val if val else None
            dialog.destroy()

        def on_skip():
            result[0] = None
            dialog.destroy()

        def on_stop():
            result[0] = "__STOP__"
            dialog.destroy()

        ok_label = "Retry" if dialog_title and "Retry" in dialog_title else "OK"
        btn_frame = ttk.Frame(dialog)
        btn_frame.pack(pady=8)
        ttk.Button(btn_frame, text=ok_label, width=10, command=on_ok).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Skip", width=10, command=on_skip).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Stop", width=10, command=on_stop).pack(side=tk.LEFT, padx=5)
        entry.bind('<Return>', on_ok)

        if alert:   # asked for by a running scan/upload: the user may be in another window
            self._get_attention(dialog)
            entry.focus_set()
        dialog.wait_window()
        return result[0]
