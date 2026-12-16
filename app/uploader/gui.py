"""The window: layout, the log, dialogs, the results window, progress and countdown."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)
from .local_config import SIS_URL


class GuiMixin:
        
    def setup_gui(self):
        # Main container
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Settings toggle — the URL and Tesseract path rarely change, so they
        # stay folded away unless opened (or Tesseract can't be found).
        self._settings_visible = False
        self.settings_toggle_btn = ttk.Button(main_frame, text="⚙ Show settings ▸",
                                              command=self._toggle_settings)
        self.settings_toggle_btn.grid(row=0, column=0, sticky=tk.W)

        # Configuration section (hidden by default)
        config_frame = ttk.LabelFrame(main_frame, text="Settings", padding="10")
        config_frame.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)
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
        ttk.Checkbutton(test_row_frame, text="Test Mode (process first patient only)",
                        variable=self.test_mode).pack(side=tk.LEFT)
        ttk.Button(test_row_frame, text="Input Test",
                   command=self._test_mrn_dialog).pack(side=tk.LEFT, padx=(10, 0))
        self.test_mode.trace_add("write", lambda *_: self._refresh_settings_button())

        # Pause between patients (0 by default; only for watching a run slowly)
        pause_frame = ttk.Frame(config_frame)
        pause_frame.grid(row=3, column=0, columnspan=3, sticky=tk.W, pady=(5, 0))
        ttk.Label(pause_frame, text="Pause between patients (seconds):").pack(side=tk.LEFT)
        pause_spin = ttk.Spinbox(pause_frame, from_=0, to=30, textvariable=self.pause_between, width=10)
        pause_spin.pack(side=tk.LEFT, padx=5)
        ttk.Label(pause_frame, text="(0 = no pause, useful for watching)").pack(side=tk.LEFT)
        
        # Processing Options
        options_frame = ttk.LabelFrame(main_frame, text="Processing Options", padding="10")
        options_frame.grid(row=2, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)

        # Mode toggle — Records or Pathology
        mode_frame = ttk.Frame(options_frame)
        mode_frame.grid(row=0, column=0, columnspan=3, sticky=tk.W, pady=2)
        ttk.Label(mode_frame, text="Mode:").pack(side=tk.LEFT, padx=(0, 8))
        ttk.Radiobutton(mode_frame, text="Records", variable=self.mode, value="Records").pack(side=tk.LEFT, padx=(0, 10))
        ttk.Radiobutton(mode_frame, text="Pathology", variable=self.mode, value="Pathology").pack(side=tk.LEFT)

        # Auto-close case checkbox
        auto_close_frame = ttk.Frame(options_frame)
        auto_close_frame.grid(row=1, column=0, columnspan=3, sticky=tk.W, pady=2)
        self.auto_close_chk = ttk.Checkbutton(auto_close_frame,
                        text="Auto-close case after upload (checks required files first)",
                        variable=self.auto_close_case)
        self.auto_close_chk.pack(side=tk.LEFT)


        # Batch folder selection
        folder_frame = ttk.LabelFrame(main_frame, text="Scanned Files", padding="10")
        folder_frame.grid(row=3, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        
        ttk.Label(folder_frame, text="Batch Folder:").grid(row=0, column=0, sticky=tk.W)
        self.folder_entry = ttk.Entry(folder_frame, width=50)
        self.folder_entry.grid(row=0, column=1, padx=5)
        ttk.Button(folder_frame, text="Browse", command=self.browse_folder).grid(row=0, column=2)
        self.check_btn = ttk.Button(folder_frame, text="Check Files", command=self.check_files)
        self.check_btn.grid(row=0, column=3, padx=(5, 0))

        self.files_label = ttk.Label(folder_frame, text="Files found: 0")
        self.files_label.grid(row=1, column=0, columnspan=2, pady=5, sticky=tk.W)

        self.check_status_label = ttk.Label(folder_frame, text="Pre-scan: not run", foreground="gray")
        self.check_status_label.grid(row=1, column=2, columnspan=2, sticky=tk.W, padx=5)

        # Control buttons
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=4, column=0, columnspan=2, pady=10)

        self.start_btn = ttk.Button(button_frame, text="Start Processing", command=self.start_processing)
        self.start_btn.grid(row=0, column=0, padx=5)

        self.stop_btn = ttk.Button(button_frame, text="Stop", command=self.stop_processing, state='disabled')
        self.stop_btn.grid(row=0, column=1, padx=5)

        ttk.Button(button_frame, text="Open Browser", command=self.open_browser).grid(row=0, column=2, padx=5)

        ttk.Button(button_frame, text="Clear History", command=self.clear_processed_history).grid(row=0, column=3, padx=5)

        # Troubleshooting button
        ttk.Button(button_frame, text="Troubleshooting Guide", command=self.show_troubleshooting).grid(row=0, column=4, padx=5)
        ttk.Button(button_frame, text="Copy OCR Debug", command=self._copy_ocr_debug).grid(row=0, column=5, padx=5)

        # Progress section
        progress_frame = ttk.LabelFrame(main_frame, text="Progress", padding="10")
        progress_frame.grid(row=5, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)

        self.progress_var = tk.StringVar(value="Ready")
        ttk.Label(progress_frame, textvariable=self.progress_var).grid(row=0, column=0, sticky=tk.W)

        self.progress_bar = ttk.Progressbar(progress_frame, mode='determinate')
        self.progress_bar.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=5)

        # Log section
        log_frame = ttk.LabelFrame(main_frame, text="Log", padding="10")
        log_frame.grid(row=6, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)

        self.log_text = scrolledtext.ScrolledText(log_frame, height=15, width=90)
        self.log_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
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

        # Settings start folded away; _apply_saved_settings may open them
        config_frame.grid_remove()

        # Make the window resizable
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(6, weight=1)
        progress_frame.columnconfigure(0, weight=1)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
    
    def show_troubleshooting(self):
        """Show troubleshooting guide window"""
        guide_window = tk.Toplevel(self.root)
        guide_window.title("Troubleshooting Guide - Finding the Right Selectors")
        guide_window.geometry("800x600")
        
        guide_text = scrolledtext.ScrolledText(guide_window, wrap=tk.WORD, width=90, height=35)
        guide_text.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)
        
        guide_content = """
TROUBLESHOOTING GUIDE — Medical Records Upload Automation
══════════════════════════════════════════════════════════


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 QUICK CHECKLIST — Check these first before anything else
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  □  Is Chrome open and loaded? (auto-launches on startup)
  □  Are you logged in to SIS Complete?
  □  Did you switch to Nursing mode in SIS?
  □  Is the correct batch folder selected?
  □  Is the correct Mode selected (Records or Pathology)?
  □  Is Test Mode enabled for a quick test run?

If all of the above are checked and it still fails, read on.


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 COMMON ERRORS AND WHAT THEY MEAN
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  ERROR: Timeout at Step X
  ─────────────────────────
  The script waited but couldn't find or click an element.
  • Check the step number in the log — it tells you exactly
    where it got stuck (e.g. "Step 4 (Add Attachment)")
  • Open DevTools (F12) and verify the element still exists
    with the same ID or selector listed in the section below
  • If the page was slow to load, try increasing the
    "Pause between patients" setting

  ERROR: stale element reference
  ───────────────────────────────
  Angular re-rendered the page between finding an element
  and clicking it. The script retries automatically for
  most elements. If it keeps happening:
  • Increase the pause between patients
  • Check if SIS recently updated its page structure

  ERROR: Failed to open browser / ChromeDriver error
  ────────────────────────────────────────────────────
  ChromeDriver version doesn't match Chrome version.
  The script uses webdriver-manager to auto-update the
  driver. If it still fails:
  • Make sure you have internet access (driver downloads
    from the web on first run)
  • Try deleting the cached driver:
      C:\\Users\\User\\.wdm\\drivers\\chromedriver\\
  • Restart the script — it will re-download the driver

  ERROR: Could not extract MRN  /  Could not extract name
  ─────────────────────────────────────────────────────────
  OCR failed to read the PDF. See the OCR section below.


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 ANGULARJS — WHY NORMAL CLICKS SOMETIMES DON'T WORK
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  SIS Complete is built on AngularJS. Elements that use
  ng-click (Angular's click handler) do NOT respond to
  regular Selenium .click() or ActionChains clicks.

  The script uses Angular's own event system for these:
    angular.element(el).triggerHandler('click')

  Affected elements in this script:
  • Attachment type selector (Facesheet + receipt, etc.)
  • Specimen Results panel button
  • Reviewed button (sr_staff_reviewed_btn0)
  • Sign Department button (router_signdep_btn)

  If one of these stops working after a SIS update, open
  DevTools, find the element, and check if it still has
  the ng-click attribute. If the attribute name changed,
  update the selector in the script.


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 RECORDS MODE — ELEMENT SELECTORS IN USE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  These are the actual selectors the script uses right now.
  If something breaks, open DevTools and verify each one.

  ┌──────────────────────────────┬──────────────────────────────────────────┐
  │ Element                      │ Selector                                 │
  ├──────────────────────────────┼──────────────────────────────────────────┤
  │ Patient search box           │ input[role='searchbox']                  │
  │ Patient search result        │ [data-test-id='patient-search-bar-result']│
  │ Attachments button           │ div[ng-click='CaseDetailsCtrl             │
  │                              │   .attachmentsClick()']                  │
  │ Un-Sign Department button    │ id="router_unsigndep_btn"                │
  │ Un-Sign Yes button           │ id="unsign_yes_btn"                      │
  │ Add Attachment button        │ //button[contains(text(),'Add Attachment')]│
  │ Select Type dropdown         │ .modal.in [data-test-id='ss_dropdown_div_']│
  │ Facesheet + receipt option   │ data-test-id="Facesheet + receipt"       │
  │ ID + Insurance Cards option  │ data-test-id="ID + Insurance Cards"      │
  │ Medical Record option        │ data-test-id="Medical Record"            │
  │ File upload input            │ id="uploadBtn"                           │
  │ Done button                  │ id="add_attachment_save"                 │
  │ Cancel button                │ id="add_attachment_cancel"               │
  │ Facesheet home button        │ id="facesheet-home-button"               │
  │ Sign Case pencil icon        │ id="cdetails_unsign_icon"                │
  │ Sign Yes button              │ id="unsign_yes_btn"                      │
  │ Error modal detector         │ data-test-id="sign-modal-override-btn"   │
  │ Error OK button              │ button.button-secondary-small text="OK"  │
  │ Attachment type cell         │ td.attached-value.file-type              │
  │                              │   span.ng-binding.ng-isolate-scope       │
  └──────────────────────────────┴──────────────────────────────────────────┘

  Method to edit: upload_single_attachment, upload_patient_files,
                  check_profile_complete, sign_department


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 PATHOLOGY MODE — ELEMENT SELECTORS IN USE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  ┌──────────────────────────────┬──────────────────────────────────────────┐
  │ Element                      │ Selector                                 │
  ├──────────────────────────────┼──────────────────────────────────────────┤
  │ Patient search box           │ input[role='searchbox']                  │
  │ Patient search result        │ [data-test-id='patient-search-bar-result']│
  │ Specimen Results panel       │ //div[@class='task-panel-text' and        │
  │                              │   contains(text(),'Specimen Results')]   │
  │ Add Attachment (path)        │ id="sr_add_attachment_btn"               │
  │ File upload input            │ id="uploadBtn"                           │
  │ Done button                  │ id="add_attachment_save"                 │
  │ Reviewed button              │ button[ng-click='specResCtrl.onReviewed  │
  │                              │ (attachment,true)'] — last in list       │
  └──────────────────────────────┴──────────────────────────────────────────┘

  Method to edit: process_path_patient

  NOTE: The Reviewed button uses Angular triggerHandler — see the
  AngularJS section above if it stops responding.


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 OCR TROUBLESHOOTING
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  • The reader only keeps a value that sits next to its own label
    (MRN, Date of Service, Patient). A loose number elsewhere on
    the page — phone, claim, group, account — is ignored.
  • If two different values look equally likely, the file is left
    for you to type. It will not guess.
  • Neither mode uses the scan date in the file name. Records uses
    the printed Date of Service. If that label cannot be read, the
    most recent case is opened. Pathology uses the Procedure Date
    or Date Collected. If that cannot be read, the most active
    case is opened.
  • When search shows several patients, the first row is not
    clicked unless it is the only row.
  • A case date that is not on screen stops that patient. Nothing
    is uploaded onto a different case. The log shows which step stopped.

  MRN not found (Records mode)
  ─────────────────────────────
  • Run "Check Files" before Start Processing — it lets you
    manually enter any MRN that OCR couldn't read
  • The log will show the raw OCR text when it fails — check
    if the MRN is present but formatted differently
    (e.g. "MR# 12345" or "MRN:12345" with no space)
  • Make sure the facesheet is the FIRST file in each group
    of 3 (files are sorted alphabetically)
  • Check Tesseract path in Configuration — default is:
      C:\\Program Files\\Tesseract-OCR\\tesseract.exe

  Name / DOB not found (Pathology mode)
  ───────────────────────────────────────
  • A Patient ID, Chart ID, or MRN on the report is the search.
    Name and date of birth are used only when that number is not there.
  • The name has to sit in the Patient / Patient Name / Patient
    Information column, written LAST, FIRST. A physician in another
    column, and a city such as Lake View or Springfield, are not the patient.
  • The case date is Collected or Procedure Date — not Received,
    Reported, Printed, or Sign-out.
  • Multi-word last and first names are supported
    (e.g. DE LA CRUZ, MARIA  or  Ana P)
  • Run "Check Files" first — it lets you type the search for any
    file the reader will not guess at
  • Expected search: a chart number, or Lastname, Firstname MM/DD/YYYY

  General OCR tips
  ─────────────────
  • Tesseract works best on clean, straight, high-contrast scans
  • Skewed or faded pages will reduce accuracy significantly
  • The script scans at 300 DPI — do not reduce this
  • Handwritten text cannot be read by Tesseract


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 HOW TO FIND A CHANGED SELECTOR IN DEVTOOLS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  1. Open SIS Complete in Chrome and navigate to the page
     where the failure occurs
  2. Press F12 to open DevTools
  3. Click the element picker icon (top-left of DevTools,
     looks like a cursor in a box), then click the element
     on the page that the script can't find
  4. Look at the highlighted HTML — note the id, class,
     data-test-id, or ng-click attribute
  5. Update the matching selector in the script
     (search the .py file for the old selector text)
  6. Test with Test Mode enabled before running a full batch

  Quick DevTools search tip:
  • Press Ctrl+F inside the Elements panel to search the DOM
  • Search for the id or data-test-id from the error log
    to see if it still exists or was renamed


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 TESTING AFTER MAKING CHANGES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  1. Enable Test Mode — processes only the first patient/file
  2. Set Pause between patients to 3–5 seconds so you can
     watch what the browser is doing
  3. Click Start Processing and watch the log
  4. If it fails, the log now shows exactly which step and
     which element caused the timeout
  5. Fix the selector, save the script, restart, and re-test
"""
        
        guide_text.insert(1.0, guide_content)
        guide_text.configure(state='disabled')  # Make read-only
        
        # Add close button
        ttk.Button(guide_window, text="Close", command=guide_window.destroy).pack(pady=5)
    
    # ------------------------------------------------------------------ #
    #  Log + main-thread UI pump                                          #
    # ------------------------------------------------------------------ #

    _LOG_MAX_LINES = 20000   # trim the on-screen log past this (the file keeps everything)

    @staticmethod
    def _log_tag(message):
        """Pick a colour for a log line from the markers already used in messages."""
        if "✗" in message or "ERROR" in message or "CRITICAL" in message:
            return "err"
        if "⚠" in message or "WARNING" in message:
            return "warn"
        if "✓" in message:
            return "ok"
        if "↷" in message:
            return "skip"
        stripped = message.strip()
        if stripped.startswith(("PATIENT ", "START PATH", "RETRY PHASE", "PROCESSING COMPLETE",
                                "PATH PROCESSING COMPLETE", "TEST MODE")):
            return "head"
        return None

    def _on_main_thread(self):
        return threading.current_thread() is self._main_thread

    def log(self, message):
        """Write a line to the log file and the on-screen log. Safe from any thread:
        worker threads queue the line, and the main thread adds it in a batch."""
        now = time.time()
        timestamp = time.strftime("%H:%M:%S", time.localtime(now))
        formatted = f"[{timestamp}] {message}\n"
        try:
            # The log FILE gets milliseconds so step timings can be measured.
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
            for line in out:
                self._log_file.write(f"[{stamp}] {line}\n")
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
        """Main thread, every 100 ms: show queued log lines, then run queued UI calls."""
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
                        self._log_file.write(f"[{time.strftime('%H:%M:%S')}] UI update failed: {e}\n")
                    except Exception:
                        pass
                self._flush_log_queue()
        finally:
            try:
                self.root.after(100, self._pump_ui)
            except tk.TclError:
                pass   # window destroyed

    def _set_title_progress(self, text=None):
        """Show run progress in the window title so it's visible from the taskbar."""
        self.root.title(f"{text} – {self._base_title}" if text else self._base_title)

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
        """Fold or unfold the Settings section (SIS URL, Tesseract path, Test Mode, pause)."""
        show = (not self._settings_visible) if show is None else show
        self._settings_visible = show
        if show:
            self._config_frame.grid()
        else:
            self._config_frame.grid_remove()
        self._refresh_settings_button()

    def _refresh_settings_button(self):
        """Button text; flags Test Mode so it is not left on unseen."""
        text = "⚙ Hide settings ▾" if self._settings_visible else "⚙ Show settings ▸"
        if self.test_mode.get():
            text += "   (Test Mode is ON: first patient only)"
        self.settings_toggle_btn.config(text=text)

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
                  font=self._log_bold_font).pack(anchor=tk.W)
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
                       "Skipped by you": "skip"}
            for result, fn, who, detail, path in rows:
                detail = " ".join(str(detail or "").split())
                iid = tree.insert("", tk.END, values=(result, fn, who, detail),
                                  tags=(tag_for.get(result, ""),))
                paths[iid] = path
        elif not stopped:
            ttk.Label(head, text="✓ Nothing needs attention.", foreground="#1a7f37",
                      font=self._log_bold_font).pack(anchor=tk.W, pady=(10, 0))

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
        ttk.Button(btns, text="Close", command=win.destroy).pack(side=tk.RIGHT)
        win.bind("<Escape>", lambda e: win.destroy())
        self._get_attention(win)

    def _clear_log(self):
        self.log_text.delete('1.0', tk.END)

    def browse_tesseract(self):
        filename = filedialog.askopenfilename(
            title="Select Tesseract executable",
            filetypes=[("Executable files", "*.exe"), ("All files", "*.*")]
        )
        if filename:
            self.tesseract_entry.delete(0, tk.END)
            self.tesseract_entry.insert(0, filename)
    
    def browse_folder(self):
        # Start one level above the last folder used: each day's scans arrive
        # as a new sibling folder there.
        last = self.batch_folder or self._settings.get("batch_folder", "")
        start_dir = os.path.dirname(last) if last else ""
        folder = filedialog.askdirectory(title="Select folder with scanned PDFs",
                                         initialdir=start_dir if os.path.isdir(start_dir) else None)
        if folder:
            self._select_batch_folder(folder)
            self._save_settings()

    def _select_batch_folder(self, folder, announce=True):
        """Make `folder` the batch folder and reset everything tied to the old one."""
        self.batch_folder = folder
        self.folder_entry.delete(0, tk.END)
        self.folder_entry.insert(0, folder)

        # Reset MRN cache whenever the folder changes
        self.mrn_cache = {}
        self.check_files_complete = False
        self.check_status_label.config(text="Pre-scan: not run", foreground="gray")

        # Count PDF files
        pdf_files = sorted([f for f in os.listdir(folder) if f.lower().endswith('.pdf')])
        if announce:
            self.log(f"Found {len(pdf_files)} PDF files in batch folder")
        else:
            self.log(f"Last batch folder reopened: {folder} ({len(pdf_files)} PDF files)")
        self._update_files_label()
    
    def _update_mode_ui(self):
        """Show the auto-close checkbox only in Records mode; hide it in Pathology."""
        if self.mode.get() == "Pathology":
            self.auto_close_chk.pack_forget()
            self.auto_close_case.set(False)
        else:
            self.auto_close_chk.pack(side=tk.LEFT)

    def _update_files_label(self):
        """Refresh the 'Files found' label based on the current folder and mode."""
        if not self.batch_folder:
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

    def browse_path_folder(self):
        folder = filedialog.askdirectory(title="Select folder with Path/Specimen PDFs")
        if folder:
            self.path_folder = folder
            self.path_folder_entry.delete(0, tk.END)
            self.path_folder_entry.insert(0, folder)
            pdf_files = sorted([f for f in os.listdir(folder) if f.lower().endswith('.pdf')])
            self.path_files_label.config(text=f"Files found: {len(pdf_files)}")
            self.log(f"Path folder: found {len(pdf_files)} PDF file(s)")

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

        self.log(f"[TEST] MRN entered: {mrn} — navigating to patient profile...")

        if not self.driver:
            self.log("[TEST] No browser open — skipping navigation")
            return

        def _navigate():
            try:
                wait = WebDriverWait(self.driver, 15)

                search_box = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "input[role='searchbox']")))
                search_box.click()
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
        dialog.geometry("620x480")
        dialog.resizable(True, True)
        dialog.grab_set()

        ttk.Label(dialog, text="Could not extract MRN from:", font=('TkDefaultFont', 9)).pack(pady=(12, 0))

        file_frame = ttk.Frame(dialog)
        file_frame.pack(fill=tk.X, padx=10)
        ttk.Label(file_frame, text=filename, font=('TkDefaultFont', 9, 'bold')).pack(side=tk.LEFT)
        if full_path and os.path.isfile(full_path):
            ttk.Button(file_frame, text="Open File",
                       command=lambda: self._open_pdf_in_chrome(full_path)).pack(side=tk.LEFT, padx=(10, 0))

        if ocr_hint:
            ttk.Label(dialog, text="OCR text (raw):").pack(pady=(10, 2))
            hint_box = scrolledtext.ScrolledText(dialog, height=10, width=72, wrap=tk.WORD,
                                                 font=('Courier', 8))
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
            val = mrn_var.get().strip()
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

    def _eta_str(self, remaining):
        """Return a human-readable ETA string based on patients/files still to go."""
        if remaining <= 0:
            return ""
        secs = remaining * self.est_secs_per_patient.get()
        mins, s = divmod(secs, 60)
        hours, mins = divmod(mins, 60)
        if hours:
            return f"~{hours}h {mins}m remaining"
        if mins:
            return f"~{mins}m {s}s remaining"
        return f"~{s}s remaining"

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
        dialog.geometry("620x480")
        dialog.resizable(True, True)
        dialog.grab_set()

        ttk.Label(dialog, text="Could not extract name or DOB from:", font=('TkDefaultFont', 9)).pack(pady=(12, 0))

        file_frame = ttk.Frame(dialog)
        file_frame.pack(fill=tk.X, padx=10)
        ttk.Label(file_frame, text=filename, font=('TkDefaultFont', 9, 'bold')).pack(side=tk.LEFT)
        if full_path and os.path.isfile(full_path):
            ttk.Button(file_frame, text="Open File",
                       command=lambda: self._open_pdf_in_chrome(full_path)).pack(side=tk.LEFT, padx=(10, 0))

        if ocr_hint:
            ttk.Label(dialog, text="OCR text (raw):").pack(pady=(10, 2))
            hint_box = scrolledtext.ScrolledText(dialog, height=10, width=72, wrap=tk.WORD,
                                                 font=('Courier', 8))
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
            val = search_var.get().strip()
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
