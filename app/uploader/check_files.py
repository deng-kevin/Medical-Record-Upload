"""Check Files: read every scan, ask about failures, then look every patient up in SIS."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)


class CheckFilesMixin:

    def check_files(self):
        """Scan every facesheet in the batch folder for its MRN.
        Files that fail OCR prompt the user for a manual entry."""
        if self.__dict__.get("_run_active") or self.__dict__.get("_checking"):
            return     # F5 or a late click during a run or Check Files: never twice
        if not self.batch_folder:
            messagebox.showerror("Error", "Please select a batch folder first")
            return
        if self._after_show_in_sis(self.check_files):
            return
        if self._folder_missing() or not self._reading_tools_ready():
            self._start_after_check = False
            return
        self._stop_preread()
        if self.mode.get() == "Records":
            count = len([f for f in os.listdir(self.batch_folder) if f.lower().endswith(".pdf")])
            if count % 3:
                if not self._ask_uneven_files(count):
                    self.log(f"Check Files not started: {count} scans is not a multiple of 3.")
                    self._start_after_check = False
                    return
                self._uneven_ok = (self.batch_folder, count)

        # Reset state
        self.mrn_cache = {}
        self.dos_cache = {}
        self.dob_cache = {}           # facesheet -> (MRN as read, DOB on the facesheet)
        self.facesheet_who = {}       # facesheet -> ((Last, First), DOB), for finding its MRN in SIS
        self.date_collected_cache = {}
        self.report_date_cache = {}
        self.check_files_complete = False
        # The folder is fixed for this check, even if Browse is used meanwhile
        # (the run works the same way), and the check counts only for it.
        self._check_folder = self.batch_folder
        self._remember_mode_folder(self.mode.get(), self.batch_folder)
        # The scans this check covers: later ones are counted as "new since Check Files".
        self._names_at_check = {n for n, _ in (self._folder_signature(self.batch_folder) or ())}
        self._check_left_out = set()
        self._typed_now, self._sis_confirmed = set(), set()
        self._new_since_logged, self._status_base = False, None
        self._check_stop = False
        self._ocr_stories = {}
        # The same path the background pre-read used, so its readings are found.
        self._tesseract_cmd = self._find_tesseract() or self.tesseract_entry.get()
        self._sis_check_on = self._sis_check_enabled()   # read here, on the window's thread
        self._set_checking_state(True)
        self.check_status_label.config(text="Scanning…", foreground="blue")

        # Worker thread does the OCR; main thread handles manual-input dialogs
        self._dialog_polling_active = True
        threading.Thread(target=self._do_check_files, daemon=True).start()
        self.root.after(100, self._poll_mrn_requests)

    def _do_check_files(self):
        """Worker thread: OCR every relevant file and populate mrn_cache.
        Records mode  → scans every 3rd file (facesheet) for MRN.
        Pathology mode → scans every file for name + DOB → search string.

        Phase 1 — scan all files without interruption; collect failures silently.
        Phase 2 — report every failure at once, then prompt for manual input."""
        try:
            mode = self.mode.get()
            self._checked_for = (mode, bool(self.test_mode.get()), self._check_folder)
            pdf_files = sorted([f for f in os.listdir(self._check_folder) if f.lower().endswith('.pdf')])

            if mode == "Records":
                scan_files = [pdf_files[i] for i in range(0, len(pdf_files), 3)]
                label = "facesheet(s)"
            else:
                scan_files = pdf_files
                label = "specimen file(s)"

            if self.test_mode.get():
                scan_files = self._first_not_done(self._check_folder, scan_files)
                label = f"{label} (TEST MODE — the first one not uploaded yet)"
            self._check_scope = (mode, scan_files)     # saved if you press Stop

            self.log("")
            self._log_banner(f"CHECK FILES  ·  {mode}  ·  {os.path.basename(self._check_folder)}  ·  "
                             f"started {time.strftime('%H:%M')}")
            self.log(f"Scanning {len(scan_files)} {label}...")

            success_count = 0
            # (filename, full_path, ocr_hint) for every file that failed OCR
            failed_items = []
            kinds = []      # (position, file, what it looks like), for _groups_shifted

            # ── Phase 1: scan everything, no blocking prompts ─────────────
            # Several files are read at once (see _ocr_workers); the log still
            # shows them one after another, in folder order.
            from concurrent.futures import ThreadPoolExecutor
            self.__dict__.setdefault("_ocr_tapes", {})
            self.__dict__.setdefault("_ocr_reads", {})
            workers = self._ocr_workers()
            if workers > 1 and len(scan_files) > 1:
                self.log(f"Reading {workers} files at a time")
            pool = ThreadPoolExecutor(max_workers=workers)
            try:
                jobs = []
                for filename in scan_files:
                    full_path = os.path.join(self._check_folder, filename)
                    job = memo = None
                    if full_path not in self._processed_files:
                        memo = self._remembered(mode, full_path)
                        if memo is None:
                            job = pool.submit(self._scan_one, mode, full_path)
                    jobs.append((filename, full_path, job, memo))

                to_read = sum(1 for j in jobs if j[2] is not None)
                read_done, read_t0 = 0, time.monotonic()
                for idx, (filename, full_path, job, memo) in enumerate(jobs, 1):
                    if self._check_stop:
                        return self._end_check_stopped()
                    if job is not None:
                        self._check_progress(f"Reading {idx}/{len(scan_files)}" + self._time_left(
                            time.monotonic() - read_t0, read_done, to_read))
                    if memo is not None:
                        # Found by an earlier Check Files, file unchanged: not read again.
                        self.mrn_cache[full_path] = memo["result"]
                        dob = memo.get("dob")
                        if isinstance(dob, list) and len(dob) == 2 and dob[0] == memo["result"]:
                            self.__dict__.setdefault("dob_cache", {})[full_path] = tuple(dob)
                        who = memo.get("who")
                        if (isinstance(who, list) and len(who) == 2 and isinstance(who[0], list)
                                and len(who[0]) == 2 and who[1]):
                            self.__dict__.setdefault("facesheet_who", {})[full_path] = (tuple(who[0]), who[1])
                        if memo.get("date"):
                            (self.dos_cache if mode == "Records"
                             else self.date_collected_cache)[full_path] = memo["date"]
                        if memo.get("report_date"):
                            self.report_date_cache[full_path] = memo["report_date"]
                        if memo.get("typed"):
                            self._typed_now.add(full_path)    # still never swapped in the SIS check
                        self.log(f"  [{idx}/{len(scan_files)}] {filename}  ↷ remembered from "
                                 f"{memo.get('when', 'an earlier Check Files')}")
                        self.log(f"    ✓ {'MRN' if mode == 'Records' else 'Search'}: {memo['result']}"
                                 + (" (you typed it)" if memo.get("typed") else "")
                                 + (f", date {memo['date']}" if memo.get("date") else ""))
                        success_count += 1
                        continue
                    if job is None:
                        self.log(f"  [{idx}/{len(scan_files)}] {filename}  ↷ already processed — skipping")
                        success_count += 1
                        continue
                    got = job.result()
                    read_done += 1
                    if got is None or self._check_stop:
                        return self._end_check_stopped()
                    kinds.append((idx, filename, self._looks_like(got.get("raw"))))

                    self.log(f"  [{idx}/{len(scan_files)}] {filename}")
                    for line in got["lines"]:
                        self.log(line)
                    result, date = got["result"], got["date"]
                    if got.get("who") and got["who"][0] and got["who"][1]:
                        self.__dict__.setdefault("facesheet_who", {})[full_path] = got["who"]
                    if date:
                        (self.dos_cache if mode == "Records" else self.date_collected_cache)[full_path] = date
                    if got["report_date"]:
                        self.report_date_cache[full_path] = got["report_date"]

                    if result:
                        self.mrn_cache[full_path] = result
                        if got.get("dob"):
                            self.__dict__.setdefault("dob_cache", {})[full_path] = (result, got["dob"])
                        self.log(f"    ✓ {'MRN' if mode == 'Records' else 'Search'}: {result}")
                        success_count += 1
                    else:
                        self.log(f"    ✗ Could not extract — will prompt after scan")
                        failed_items.append((filename, full_path, got["raw"]))
            finally:
                pool.shutdown(wait=True, cancel_futures=True)

            # Records: a facesheet slot that isn't a facesheet means the groups of 3
            # have shifted (a scan missing or extra), before anything is asked or uploaded.
            if mode == "Records" and self._groups_shifted(kinds):
                self._start_after_check = False
                self._dialog_polling_active = False
                self._ui(self._set_checking_state, False)
                self._ui(lambda: self.check_status_label.config(
                    text="Stopped: check the folder", foreground="orange"))
                return

            # ── Phase 2: report all failures, then prompt one by one ──────
            skipped = []
            # Records: an MRN the scan didn't give is looked up in SIS by the facesheet's
            # name and DOB first (one patient with that name and exact DOB, or nothing).
            if (failed_items and mode == "Records" and self.__dict__.get("_sis_check_on", True)
                    and self._sis_ready()):
                still = []
                for filename, full_path, ocr_hint in failed_items:
                    if self._check_stop:
                        return self._end_check_stopped()
                    found = self._mrn_from_facesheet_name(full_path)
                    if found:
                        self.mrn_cache[full_path] = found
                        self.__dict__.setdefault("dob_cache", {})[full_path] = (
                            found, self.facesheet_who[full_path][1])
                        self.log(f"  {filename}: MRN not readable on the scan; SIS has one patient with "
                                 f"its name and DOB — MRN {found}")
                        self._note_fix(full_path, f"Check Files: OCR found no MRN; found in SIS by the "
                                                  f"facesheet's name and DOB: {found}", found)
                        success_count += 1
                    else:
                        still.append((filename, full_path, ocr_hint))
                failed_items = still
            if failed_items:
                self.log(f"\n{'─'*60}")
                self.log(f"SCAN COMPLETE — {len(failed_items)} file(s) need manual input:")
                for i, (fn, _, _) in enumerate(failed_items, 1):
                    self.log(f"  {i}. {fn}")
                self.log(f"{'─'*60}")

                for filename, full_path, ocr_hint in failed_items:
                    self._check_progress("Waiting for your answer…")
                    self.log(f"\n  Prompting for: {filename}")
                    self._mrn_request_q.put((filename, full_path, ocr_hint, "", None))
                    result = self._mrn_response_q.get()  # blocks until user responds

                    if result == "__STOP__":
                        return self._end_check_stopped()
                    elif result:
                        self.mrn_cache[full_path] = result
                        if mode == "Records":
                            # Extract date of service from the stored OCR text for this file
                            # (dos_cache may already have it from Phase 1 if text was readable)
                            if full_path not in self.dos_cache:
                                d = self._search_date(ocr_hint, self._DATE_OF_SERVICE_LABELS)
                                if d:
                                    self.dos_cache[full_path] = d
                        else:
                            if full_path not in self.date_collected_cache:
                                d = self._search_date(ocr_hint, self._DATE_COLLECTED_LABELS)
                                if d:
                                    self.date_collected_cache[full_path] = d
                        self.log(f"  ✓ Entered manually: {result}")
                        self._typed_now.add(full_path)
                        self._note_fix(full_path, f"Check Files: OCR found nothing. You typed: {result}", result)
                        success_count += 1
                    else:
                        self.log(f"  — Skipped")
                        skipped.append(filename)
                        self._note_outcome(full_path, "skipped",
                                           note="Check Files: OCR found nothing. You chose Skip.")

            self._store_check_results(mode, scan_files)     # kept even if SIS is never reached

            # ── Phase 3: look every patient up in SIS (opens charts, uploads nothing)
            sis_note = self._check_patients_in_sis(mode, scan_files, skipped)
            if sis_note == "__STOP__":
                self._store_check_results(mode, scan_files)
                return
            self._store_check_results(mode, scan_files)
            success_count = sum(1 for f in scan_files
                                if (os.path.join(self._check_folder, f) in self.mrn_cache
                                    and os.path.join(self._check_folder, f) not in self._check_left_out)
                                or os.path.join(self._check_folder, f) in self._processed_files)

            # ── Summary ───────────────────────────────────────────────────
            unit = "MRNs" if mode == "Records" else "patients"
            self.log(f"\n{'='*60}")
            self.log(f"Check Files complete: {success_count}/{len(scan_files)} {unit} ready")
            # How long the run should take, from recent runs on this computer.
            to_do = sum(1 for f in scan_files
                        if (p := os.path.join(self._check_folder, f)) in self.mrn_cache
                        and p not in self._check_left_out and p not in self._processed_files)
            per = self._learned_secs(mode)
            eta = self._duration_words(per * to_do) if per and to_do else ""
            if eta:
                what = "patient" if mode == "Records" else "report"
                self.log(f"Run time: about {eta} for {to_do} {what}(s) "
                         f"(~{int(round(per))} s each in your recent runs)")
            if sis_note:
                self.log(sis_note)
            if skipped:
                self.log(f"Skipped ({len(skipped)}):")
                for f in skipped:
                    self.log(f"  • {f}")
            self.log(f"{'='*60}")
            debug_path = self._write_ocr_debug()
            if debug_path:
                look = sum(1 for p, st in self._ocr_stories.items() if self._story_verdict(p, st)[2])
                self.log(f"OCR debug saved ({look} file(s) need a look): {debug_path}")
                if look:
                    self.log("Click Copy OCR Debug and paste it into the chat to improve the reading.")

            self.check_files_complete = True
            self._dialog_polling_active = False

            status_text = f"✓ {success_count}/{len(scan_files)} {unit} ready" + (f"  ·  ~{eta}" if eta else "")
            color = "green" if not skipped else "orange"
            self._ui(lambda: self.check_status_label.config(text=status_text, foreground=color))
            self._ui(self._set_checking_state, False)

            # Started from Start Processing: go straight on to the run
            if self.__dict__.pop("_start_after_check", False):
                to_upload = [f for f in scan_files
                             if os.path.join(self._check_folder, f) in self.mrn_cache
                             and os.path.join(self._check_folder, f) not in self._check_left_out
                             and os.path.join(self._check_folder, f) not in self._processed_files]
                if to_upload:
                    self.log("Check Files is done. Starting the run.")
                    self._ui(self.start_processing)
                else:
                    self.log("Nothing is left to upload, so the run was not started.")

        except Exception as e:
            self.log(f"ERROR in Check Files: {short_error(e)}")
            self.log(f"    Where: {short_trace()}")
            self._start_after_check = False
            self._dialog_polling_active = False
            self._ui(lambda: self.check_status_label.config(
                text="Check failed — see log", foreground="red"))
            self._ui(self._set_checking_state, False)

    def _first_not_done(self, folder, names, group=1):
        """Test Mode: the first file (or patient: a group of 3 files, judged by its
        first file) that isn't uploaded yet, so a second test run tries the next
        one instead of skipping the one already done. All done: the first."""
        done = getattr(self, "_processed_files", None) or set()
        for i in range(0, len(names), group):
            if os.path.join(folder, names[i]) not in done:
                return names[i:i + group]
        return names[:group]

    @staticmethod
    def _ocr_workers():
        """How many scans Check Files reads at once: one per core, keeping one
        core free for the window and Chrome; at most 3 (a 4th barely helps)."""
        return max(1, min(3, (os.cpu_count() or 2) - 1))

    def _scan_one(self, mode, full_path):
        """Read one scan, or take its reading from the background pre-read.
        Runs on a reading thread, beside others. Returns None when Check Files
        was stopped before this file began."""
        if self._check_stop:
            return None
        got = self._take_preread(mode, full_path)
        if got is not None:
            return got
        return self._read_scan(mode, full_path)

    def _read_scan(self, mode, full_path):
        """OCR one scan. Its log lines are held and handed back, so the log
        shows each file in one piece."""
        hold = self._held_log()
        hold.lines = []
        self._scan_mode = mode
        try:
            if mode == "Records":
                result = self.extract_mrn_from_pdf(full_path)
                # Date read right after the OCR, whether the MRN was found or not
                date = self._extract_date_of_service()
                report_date = None
                dob = self._structured_dob
                who = (self._structured_name, dob)
            else:
                result = self._pathology_search_from_pdf(full_path)
                date = self._extract_date_collected()
                report_date = getattr(self, "_structured_report_date", None)
                dob = None
                who = None
            self._record_ocr_debug(full_path, result or None, date)
            self._note_ocr_read(full_path, result or None, date)
            return {"result": result, "date": date, "report_date": report_date, "dob": dob, "who": who,
                    "raw": self._last_ocr_text_raw, "lines": hold.lines}
        finally:
            hold.lines = None

    # ------------------------------------------------------------------ #
    #  Background pre-read: the scans are read while you sign in to SIS   #
    # ------------------------------------------------------------------ #

    def _scan_key(self, mode, path):
        """A reading is reused only for the same file (size and time unchanged),
        mode and Tesseract."""
        try:
            st = os.stat(path)
        except OSError:
            return None
        return (mode, path, st.st_size, int(st.st_mtime), self.__dict__.get("_tesseract_cmd"))

    def _start_preread(self):
        """Main thread: read the folder's scans in the background, as many at a
        time as Check Files (one core stays free for the window and Chrome).
        Check Files then takes these readings instead of reading again. Starting
        again (another folder or mode) drops what the last one had not begun."""
        self._preread_gen = self.__dict__.get("_preread_gen", 0) + 1
        if (not self.batch_folder or self.__dict__.get("_run_active")
                or self.__dict__.get("_checking")):
            return
        tess = self._find_tesseract()
        if not tess:
            return
        self._tesseract_cmd = tess
        mode, folder, gen = self.mode.get(), self.batch_folder, self._preread_gen
        pdfs = self._pdfs_in(folder)
        done = getattr(self, "_processed_files", None) or set()
        todo = [os.path.join(folder, f) for f in (pdfs[::3] if mode == "Records" else pdfs)]
        todo = [p for p in todo if p not in done
                and self._scan_key(mode, p) not in self.__dict__.get("_preread", {})
                and self._remembered(mode, p) is None]
        if not todo:
            return
        cache = self.__dict__.setdefault("_preread", {})
        busy = self.__dict__.setdefault("_preread_busy", {})
        votes = []      # what each scan read looks like, for _judge_mode

        def work(path):
            if self._preread_gen != gen:
                return 0
            key = self._scan_key(mode, path)
            if key is None:         # the file is gone (moved or renamed meanwhile)
                return 0
            event = busy[path] = threading.Event()
            try:
                if self._preread_gen != gen:
                    return 0
                got = self._read_scan(mode, path)
                votes.append(self._looks_like(got.get("raw")))
                self._judge_mode(mode, folder, votes)
                got["keep"] = {"story": self.__dict__.get("_ocr_stories", {}).get(path),
                               "tape": self.__dict__.get("_ocr_tapes", {}).get(path),
                               "read": self.__dict__.get("_ocr_reads", {}).get(path)}
                cache[key] = got
                return 1
            except Exception:
                return 0
            finally:
                event.set()
                busy.pop(path, None)

        def run():
            from concurrent.futures import ThreadPoolExecutor
            # Only the first read is logged. Later ones (new scans arriving while
            # you scan a stack) are quiet: the file count above already shows them.
            first = not self.__dict__.get("_preread_announced")
            if first:
                self._preread_announced = True
                self.log(f"Reading the {len(todo)} scan(s) in the background while you sign in, "
                         "so Check Files will be quicker.")
            with ThreadPoolExecutor(max_workers=self._ocr_workers()) as pool:
                read = sum(pool.map(work, todo))
            if first and read and self._preread_gen == gen:
                self.log(f"{read} scan(s) read in the background. Check Files will use them.")
            if self._preread_gen == gen:
                self._judge_mode(mode, folder, votes, final=True)
        threading.Thread(target=run, daemon=True).start()

    def _schedule_preread(self, delay=1500):
        """Start the pre-read shortly (after the folder or mode changed, or at
        startup once Poppler is being set up). Several changes in a row start it once."""
        pending = self.__dict__.get("_preread_after")
        if pending is not None:
            try:
                self.root.after_cancel(pending)
            except Exception:
                pass
        self._preread_gen = self.__dict__.get("_preread_gen", 0) + 1   # drop the old folder's work now
        def go():
            self._preread_after = None
            self._start_preread()
        self._preread_after = self.root.after(delay, go)

    def _groups_shifted(self, kinds):
        """Records: every first scan of 3 should be a facesheet. Measured on a real
        folder: all 10 facesheets looked like one, and none of the 20 other scans
        did. When most do and some don't, a scan is probably missing or extra:
        the patient before the odd one and everyone after would get the wrong
        files. Asks to stop; True when Check Files should stop."""
        if len(kinds) < 3:
            return False
        faces = [k for k in kinds if k[2] == "Records"]
        odd = [k for k in kinds if k[2] != "Records"]
        if not odd or len(faces) < max(2, (len(kinds) + 1) // 2):
            return False
        first = odd[0]
        self.log(f"\n⚠ {len(odd)} of the {len(kinds)} first-of-three scans don't look like a facesheet: "
                 + ", ".join(f"{fn} (patient {pos})" for pos, fn, _ in odd[:6])
                 + (" …" if len(odd) > 6 else ""))
        stop = self._ui_wait(
            messagebox.askyesno, "Check the folder",
            f"{first[1]} should be a facesheet (the first scan of a patient), but it doesn't look "
            f"like one, while {len(faces)} other first scans do.\n\n"
            "A scan is probably missing or extra just before it. Then the patient before it and "
            "every patient after it would get the wrong files, on the wrong chart.\n\n"
            "Stop Check Files so you can check the folder?", icon="warning", default="yes")
        if stop:
            self.log("Check Files stopped: check the folder's scans are in groups of 3, in order.")
        else:
            self.log("You chose to go on although the groups of 3 may have shifted.")
        return bool(stop)

    @staticmethod
    def _looks_like(raw):
        """'Pathology' or 'Records' (a facesheet) from a scan's OCR text, or None.
        Measured: 'specimen' and 'pathology' were in all 48 saved Pathology
        reports and in no facesheet; insurance / guarantor / emergency contact
        in every facesheet and in no Pathology report."""
        text = (raw or "").lower()
        if "specimen" in text and "pathology" in text:
            return "Pathology"
        if sum(w in text for w in ("insurance", "guarantor", "emergency contact")) >= 2:
            return "Records"
        # The top half of a facesheet (read alone since facesheets are read top
        # first): its demographic labels. 3 of these 5 were in the top half of all
        # 68 saved facesheets and of 20 more, in no Pathology report, and in none
        # of 40 insurance-card and medical-record scans (not one of the 5 there).
        if sum(w in text for w in ("ethnicity", "religion", "pronouns", "marital", "laterality")) >= 3:
            return "Records"
        return None

    def _judge_mode(self, mode, folder, votes, final=False):
        """After the background reading of a few scans: when they plainly are the
        other kind, ask once per folder whether to switch mode (reading
        threads call this side by side: the lock makes it one question)."""
        with self.__dict__.setdefault("_mode_lock", threading.Lock()):
            if self.__dict__.get("_mode_judged") == (folder, mode):
                return
            seen = [v for v in votes if v]
            if len(votes) < (2 if final else 6) and not (final and seen):
                return
            other = "Pathology" if mode == "Records" else "Records"
            if seen and seen.count(other) >= 2 and mode not in seen:
                self._mode_judged = (folder, mode)
                self._ui(self._suggest_mode, mode, other, folder)
            elif len(votes) >= 6 or final:
                self._mode_judged = (folder, mode)

    def _suggest_mode(self, mode, other, folder):
        """Main thread. Ask; switching mode starts the reading again for it."""
        if self.batch_folder != folder or self.mode.get() != mode:
            return              # already changed meanwhile
        if self.__dict__.get("_run_active") or self.__dict__.get("_checking"):
            self._mode_judged = None    # never switch mode under a run or Check Files
            return
        what = "Pathology reports" if other == "Pathology" else "Records scans (facesheets)"
        self.log(f"⚠ These scans look like {what}, but the mode is {mode}.")
        if messagebox.askyesno(
                "Check the mode",
                f"The scans in this folder look like {what}, but the mode is {mode}.\n\n"
                f"Switch to {other}?", icon="warning"):
            self.mode.set(other)
            self.log(f"Mode switched to {other}.")

    def _stop_preread(self):
        """Check Files or a run begins: the pre-read takes no new files (a file
        it is reading now is finished and used)."""
        self._preread_gen = self.__dict__.get("_preread_gen", 0) + 1

    def _take_preread(self, mode, path):
        """The background reading of this scan, if there is one (waits for a
        reading still in progress). It is used once."""
        event = self.__dict__.get("_preread_busy", {}).get(path)
        if event is not None:
            event.wait(120)
        got = self.__dict__.get("_preread", {}).pop(self._scan_key(mode, path), None)
        if got is None:
            return None
        keep = got.pop("keep", {})
        for store, value in (("_ocr_stories", keep.get("story")), ("_ocr_tapes", keep.get("tape")),
                             ("_ocr_reads", keep.get("read"))):
            if value is not None:
                self.__dict__.setdefault(store, {})[path] = value
        return got

    def _end_check_stopped(self):
        self.log("  — Check Files stopped by user")
        scope = self.__dict__.pop("_check_scope", None)
        if scope:
            self._store_check_results(*scope)   # what was read so far isn't read again
        self._start_after_check = False
        self._dialog_polling_active = False
        self._ui(self._set_checking_state, False)
        self._ui(lambda: self.check_status_label.config(text="Stopped by user", foreground="orange"))
        return None

    def _sis_ready(self):
        """True when Chrome is open on SIS with the patient search box showing."""
        if not self.driver:
            return False
        try:
            # A blank or Chrome page can't be SIS: no need to wait for its search box.
            if (self.driver.current_url or "").startswith(("about:", "data:", "chrome:", "chrome-error:")):
                return False
        except Exception:
            return False                      # Chrome is gone
        try:
            WebDriverWait(self.driver, 3).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, "input[role='searchbox']")))
            return True
        except Exception:
            return False

    @staticmethod
    def _search_from_row(row_text):
        """'ROSS, ANNA B 12345 Female, 01/02/1950 (76 yrs)' -> 'Ross, Anna B 01/02/1950'."""
        m = re.match(r"^\s*([^,]+?)\s*,\s*([^\d]+?)\s+\d.*?(\d{2}/\d{2}/\d{4})", row_text or "")
        if not m:
            return None
        return f"{m.group(1).strip().title()}, {m.group(2).strip().title()} {m.group(3)}"

    def _check_progress(self, text):
        """Where Check Files is, next to the folder ("Reading 7/20 · about 40 s left")."""
        label = self.__dict__.get("check_status_label")
        if label is not None:
            self._ui(lambda: label.config(text=text, foreground="blue"))

    @staticmethod
    def _time_left(elapsed, done, total):
        """" · about N s left" from the pace so far (files read at once included);
        nothing until two files are read, or when none are left."""
        if done < 2 or total <= done:
            return ""
        left = elapsed / done * (total - done)
        if left < 60:
            return f" · about {max(5, int(round(left / 5.0)) * 5)} s left"
        return f" · about {int(round(left / 60.0))} min left"

    def _mrn_from_facesheet_name(self, full_path):
        """Records: the MRN of the one SIS patient with this facesheet's name and
        exact DOB, or None (not read, nobody, or more than one)."""
        who = self.__dict__.get("facesheet_who", {}).get(full_path)
        if not who or not who[0] or not who[1]:
            return None
        try:
            return self._records_mrn_by_name(who[0][0], who[0][1], who[1])
        except Exception as e:
            self.log(f"    (looking the patient up by name failed: {short_error(e)})")
            return None

    def _sis_check_one(self, mode, full_path, search, date, name_fallback=True):
        """Find this patient and the case the run would use, the same way the
        run does, without uploading anything.
        Returns (problem or None, better search text or None).
        Records: an MRN that finds nobody, or a patient with another DOB, is looked
        up by the facesheet's name and DOB; the MRN found is used only if it then
        passes this same check (chart, MRN, case on the date). name_fallback=False
        for an MRN you typed: it is checked as typed, never swapped."""
        wait = WebDriverWait(self.driver, 15)
        self._last_failure_hint = ""
        self._fallback_row_text = None
        self._dismiss_blockers()
        box = self._click_search_box(wait)
        box.send_keys(Keys.CONTROL + 'a')
        box.send_keys(Keys.DELETE)
        box.send_keys(search)
        if not self._click_search_result(
                wait, search, dob=self._facesheet_dob(full_path, search) if mode == "Records" else None):
            hint = getattr(self, "_last_failure_hint", "") or ""
            nobody = "no visible patient" in hint
            if mode == "Records" and name_fallback and (nobody or self.__dict__.get("_last_dob_conflict")):
                found = self._mrn_from_facesheet_name(full_path)
                if found and found != search:
                    self.log(f"    MRN {search} is not this patient; SIS has one patient with the "
                             f"facesheet's name and DOB: MRN {found}. Checking it...")
                    problem, better = self._sis_check_one(mode, full_path, found, date, name_fallback=False)
                    if not problem:
                        self.__dict__.setdefault("dob_cache", {})[full_path] = (
                            found, self.facesheet_who[full_path][1])
                        return None, better or found      # the caller notes the swap
                    # The right patient is found; what is left is about them, not the MRN.
                    return (f"MRN {search} is not this patient. SIS has the facesheet's name and "
                            f"DOB as MRN {found}, but: {problem}", None)
                self._last_failure_hint = hint
            if not (mode == "Pathology" and nobody
                    and self._path_search_by_last_name(wait, search)):
                if nobody:
                    return (f"SIS found no patient for '{search}'"
                            + (" (the last name + DOB search found no match either)."
                               if mode == "Pathology" else "."), None)
                return (hint or f"More than one patient matches '{search}'.", None)
        try:
            self._wait_chart(EC.presence_of_element_located(
                (By.CSS_SELECTOR, ".panel-default.ng-isolate-scope")))
        except TimeoutException:
            return ("The chart opened but no case showed on it.", None)
        self._settle_case_panels()   # Angular finishing the case panels (was a fixed 0.5 s)
        if mode == "Records":
            if self._chart_conflicts_with_mrn(search):
                return (self._last_failure_hint, None)
            if date:
                if not self._find_panel_by_date(date):
                    dates = self._log_open_panel_dates()
                    return (f"No case dated {date} on this chart "
                            f"(cases: {', '.join(dates[:6]) or 'none'}).", None)
            elif not self._most_recent_case_panel()[0]:
                return ("No Date of Service on the facesheet and no case on this chart.", None)
        else:
            if date:
                if not self._find_panel_by_date(date, closest_fallback=True):
                    dates = self._log_open_panel_dates()
                    return (f"No case within 7 days of {date} on this chart "
                            f"(cases: {', '.join(dates[:6]) or 'none'}).", None)
            elif self._pick_case_without_date(full_path) is None:
                return ("No readable collected date, and no case on this chart fits.", None)
        better = self._search_from_row(self._fallback_row_text) if self._fallback_row_text else None
        return (None, better)

    def _sis_check_lost(self):
        """After a lookup failed: is SIS still there? Chrome closed, or signed out
        (and not signed in again): a note to end the SIS check with. Otherwise
        None, and the check goes on. Each lookup on a dead or signed-out page
        would wait ~30 s for a search box that never comes."""
        if not self._browser_alive():
            return ("Chrome was closed during the SIS check, so the rest were not looked up. "
                    "The run will check them as it goes.")
        if self._signed_out() and not self._wait_for_sign_in("Check Files"):
            return ("Signed out of SIS during the SIS check, so the rest were not looked up. "
                    "The run will check them as it goes.")
        return None

    def _check_patients_in_sis(self, mode, scan_files, skipped):
        """Check Files phase 3. Every patient is looked up in SIS now, so a wrong
        name, MRN or missing case is asked about here instead of mid-run.
        Returns a summary line, "" when SIS was not open, or "__STOP__"."""
        self._check_left_out = set()
        todo = [(f, os.path.join(self._check_folder, f)) for f in scan_files]
        todo = [(f, fp) for f, fp in todo
                if fp in self.mrn_cache and fp not in self._processed_files]
        if not todo:
            return ""
        date_of = (self.__dict__.get("dos_cache" if mode == "Records" else "date_collected_cache")
                   or {}).get
        known = [(f, fp) for f, fp in todo
                 if self._sis_remembered(mode, fp, self.mrn_cache[fp], date_of(fp))]
        if known:
            self.__dict__.setdefault("_sis_confirmed", set()).update(fp for _, fp in known)
            todo = [t for t in todo if t not in known]
            self.log(f"\n{len(known)} patient(s) were found in SIS (patient and case) by an earlier "
                     f"Check Files, with the same search and date: not looked up again.")
            if not todo:
                return f"SIS check: {len(known)}/{len(known)} patient(s) and cases found (remembered)"
        if not self.__dict__.get("_sis_check_on", True):
            return ("Note: the SIS check is off (Settings), so patients were not looked up "
                    "in SIS. The run will check them as it goes.")
        if not self._sis_ready():
            return ("Note: SIS was not open (or not signed in), so patients were not "
                    "looked up in SIS. The run will check them as it goes.")
        self.log(f"\n{'='*60}")
        self.log(f"CHECKING {len(todo)} PATIENT(S) IN SIS (nothing is uploaded)")
        self.log(f"{'='*60}")
        confirmed = self.__dict__.setdefault("_sis_confirmed", set())
        typed_now = self.__dict__.setdefault("_typed_now", set())   # never swapped by name
        problems, unchecked = [], []
        lost = None
        for idx, (filename, fp) in enumerate(todo, 1):
            if self._check_stop:
                return self._end_check_stopped() or "__STOP__"
            search = self.mrn_cache[fp]
            self._check_progress(f"Checking in SIS {idx}/{len(todo)}")
            self.log(f"  [{idx}/{len(todo)}] {filename}: {search}")
            try:
                problem, better = self._sis_check_one(mode, fp, search, date_of(fp),
                                                      name_fallback=fp not in typed_now)
            except Exception as e:
                unchecked.append((filename, fp))
                self.log(f"    ⚠ Could not check ({error_detail(e)[:80]}) — "
                         f"it is looked up once more at the end")
                self._note_fix(fp, f"SIS check: could not check ({error_detail(e)[:80]})")
                lost = self._sis_check_lost()
                if lost:
                    unchecked.extend(todo[idx:])
                    self.log(f"  ⚠ {lost}")
                    break
                continue
            if better and better != search:
                self.mrn_cache[fp] = better
                self.log(f"    ✓ SIS lists this patient as '{better}' — the run will search that")
                if mode == "Pathology":
                    self._note_fix(fp, f"SIS check: '{search}' found nobody; the last name + DOB search "
                                       f"found the patient, listed in SIS as '{better}'", better)
                else:   # Records: the MRN found nobody, or a patient with another DOB
                    self._note_fix(fp, f"SIS check: MRN '{search}' was not this patient; SIS lists "
                                       f"them as '{better}' (found by the facesheet's name and DOB)", better)
            if problem:
                self.log(f"    ✗ {problem}")
                problems.append((filename, fp, problem))
                self._note_fix(fp, f"SIS check: {problem}")
            else:
                self.log("    ✓ Patient and case found")
                confirmed.add(fp)

        # ── Automatic recheck: each patient not confirmed is looked up once more
        # before you're asked. SIS can be slow to list a patient or draw a case,
        # so a second look often finds it. Only what fails twice comes to you.
        if (problems or unchecked) and not lost:
            again = [(fn, fp) for fn, fp, _ in problems] + unchecked
            self.log(f"\n{'='*60}")
            self.log(f"AUTOMATIC RECHECK: {len(again)} patient(s) looked up once more "
                     f"before you're asked")
            self.log(f"{'='*60}")
            first = {fp: problem for _, fp, problem in problems}
            problems, unchecked = [], []
            for n, (filename, fp) in enumerate(again):
                if self._check_stop:
                    return self._end_check_stopped() or "__STOP__"
                search = self.mrn_cache[fp]
                self.log(f"  {filename}: {search}")
                try:
                    problem, better = self._sis_check_one(mode, fp, search, date_of(fp),
                                                          name_fallback=fp not in typed_now)
                except Exception as e:
                    why = error_detail(e)[:80]
                    if fp in first:       # failed before with a real answer: ask about that
                        problems.append((filename, fp, first[fp]))
                        self.log(f"    ⚠ Could not check again ({why}) — you'll be asked")
                    else:
                        unchecked.append((filename, fp))
                        self.log(f"    ⚠ Could not check again ({why}) — the run will try it as usual")
                    lost = self._sis_check_lost()
                    if lost:
                        unchecked.extend(t for t in again[n + 1:] if t[1] not in first)
                        problems.extend((fn, p, first[p]) for fn, p in again[n + 1:] if p in first)
                        self.log(f"  ⚠ {lost}")
                        break
                    continue
                if problem:
                    problems.append((filename, fp, problem))
                    self.log(f"    ✗ Still: {problem}")
                    self._note_fix(fp, f"SIS check, automatic recheck: {problem}")
                    continue
                if better and better != search:
                    self.mrn_cache[fp] = better
                    self.log(f"    SIS lists this patient as '{better}' — the run will search that")
                self.log("    ✓ Found on the second look — nothing to ask")
                confirmed.add(fp)
                self._note_fix(fp, "SIS check, automatic recheck: patient and case found",
                               self.mrn_cache[fp] if better and better != search else None)

        if problems and lost:
            # Nothing can be looked up now: the run asks about these as it goes.
            unchecked.extend((fn, fp) for fn, fp, _ in problems)
            problems = []
        if problems:
            self.log(f"\n{'─'*60}")
            self.log(f"SIS CHECK — {len(problems)} file(s) need a look:")
            for i, (fn, _, _) in enumerate(problems, 1):
                self.log(f"  {i}. {fn}")
            self.log(f"{'─'*60}")
        fixed = 0
        for filename, fp, problem in problems:
            current = self.mrn_cache[fp]
            while True:
                hint = (f"Checked in SIS: {problem}\n\nSearch used: {current}\n\n"
                        f"Type a corrected search and click OK to check it again. If the "
                        f"case is missing in SIS, add it there first, then click OK with "
                        f"the same text. Skip leaves this file out of the run.")
                self.log(f"\n  Asking about: {filename}")
                self._check_progress("Waiting for your answer…")
                self._mrn_request_q.put((filename, fp, hint, current, "Check in SIS"))
                answer = self._mrn_response_q.get()
                self._check_progress("Checking in SIS…")
                if answer == "__STOP__":
                    return self._end_check_stopped() or "__STOP__"
                if not answer:
                    self._check_left_out.add(fp)
                    skipped.append(filename)
                    self.log("  — Skipped: left out of the run (not marked as done)")
                    self._note_outcome(fp, "left out", note="Check in SIS: you chose Skip")
                    break
                same = answer.strip() == current
                current = answer.strip()
                # You have looked: the facesheet's DOB no longer overrules your answer.
                self.__dict__.get("dob_cache", {}).pop(fp, None)
                self.log(f"  Checking again: {current}")
                try:
                    # What you typed is checked as typed: never swapped for a name match.
                    problem, better = self._sis_check_one(mode, fp, current, date_of(fp),
                                                          name_fallback=False)
                except Exception as e:
                    problem, better = f"Could not check ({error_detail(e)[:80]})", None
                you = ("Check in SIS: you clicked OK with the same text (case added in SIS?)"
                       if same else f"Check in SIS: you typed '{current}'")
                if not problem:
                    self.mrn_cache[fp] = better or current
                    self.log(f"  ✓ Patient and case found — the run will use '{self.mrn_cache[fp]}'")
                    confirmed.add(fp)
                    typed_now.add(fp)             # your answer: remembered as typed, never swapped
                    self._note_fix(fp, f"{you} -> patient and case found"
                                       + (f"; SIS lists them as '{better}'" if better and better != current else ""),
                                   self.mrn_cache[fp])
                    fixed += 1
                    break
                self.log(f"  ✗ {problem}")
                self._note_fix(fp, f"{you} -> {problem}")
        ok = len(todo) - len(problems) - len(unchecked) + fixed + len(known)
        note = (f"SIS check: {ok}/{len(todo) + len(known)} patient(s) and cases found"
                + (f" ({len(known)} remembered)" if known else ""))
        if unchecked:
            note += f", {len(unchecked)} could not be checked"
        if self._check_left_out:
            note += f", {len(self._check_left_out)} left out of the run"
        return note

    # ------------------------------------------------------------------ #
    #  What Check Files found, remembered across restarts                 #
    # ------------------------------------------------------------------ #
    # app/data/check_results.json: per scan (path), what Check Files found: the
    # MRN or search, its dates, whether you typed it, and the search and date SIS
    # found the patient and case with. Used again only for the same file (size
    # and modified time unchanged) in the same mode. Only Clear History forgets it.

    def _check_memory_path(self):
        return os.path.join(self._data_dir, "check_results.json")

    def _check_memory(self):
        """{normalized path: entry}, read from disk once."""
        with self.__dict__.setdefault("_check_memory_lock", threading.Lock()):
            mem = self.__dict__.get("_check_memory_data")
            if mem is None:
                mem = {}
                if "_data_dir" not in self.__dict__:     # no data folder: nothing remembered
                    return mem
                try:
                    with open(self._check_memory_path(), encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict) and isinstance(data.get("files"), dict):
                        mem = {k: v for k, v in data["files"].items() if isinstance(v, dict)}
                except FileNotFoundError:
                    pass
                except Exception as e:
                    self.log(f"Note: what earlier Check Files found could not be read ({e}); "
                             "the scans are read again.")
                self._check_memory_data = mem
            return mem

    @staticmethod
    def _memo_key(path):
        return os.path.normcase(os.path.abspath(path))

    @staticmethod
    def _file_sig(path):
        try:
            st = os.stat(path)
            return st.st_size, int(st.st_mtime)
        except OSError:
            return None

    def _remembered(self, mode, path):
        """What an earlier Check Files found for this scan, or None (another mode,
        or the file changed since)."""
        try:
            e = self._check_memory().get(self._memo_key(path))
            if (not e or e.get("mode") != mode or not e.get("result")
                    or self._file_sig(path) != (e.get("size"), e.get("mtime"))):
                return None
            return e
        except Exception:
            return None

    def _sis_remembered(self, mode, path, search, date):
        """True when an earlier Check Files found this patient and case in SIS with
        the same search and date."""
        e = self._remembered(mode, path)
        sis = (e or {}).get("sis")
        return bool(sis and sis.get("search") == search and sis.get("date") == date)

    def _store_check_results(self, mode, scan_files):
        """Save what this Check Files has found (called after the questions and
        again after the SIS check). Never stops Check Files."""
        try:
            mem = self._check_memory()
            date_of = (self.dos_cache if mode == "Records" else self.date_collected_cache).get
            typed = self.__dict__.get("_typed_now", set())
            confirmed = self.__dict__.get("_sis_confirmed", set())
            for f in scan_files:
                fp = os.path.join(self._check_folder, f)
                result = self.mrn_cache.get(fp)
                sig = self._file_sig(fp)
                if not result or not sig or fp in self._check_left_out:
                    continue
                key = self._memo_key(fp)
                old = mem.get(key) or {}
                entry = {"mode": mode, "size": sig[0], "mtime": sig[1], "result": result,
                         "date": date_of(fp), "report_date": self.report_date_cache.get(fp),
                         "typed": fp in typed or (bool(old.get("typed")) and old.get("result") == result
                                                  and old.get("mode") == mode),
                         "when": time.strftime("%Y-%m-%d %H:%M")}
                if fp in self.__dict__.get("dob_cache", {}):
                    entry["dob"] = list(self.dob_cache[fp])
                who = self.__dict__.get("facesheet_who", {}).get(fp)
                if who and who[0] and who[1]:
                    entry["who"] = [list(who[0]), who[1]]     # for finding its MRN by name
                if fp in confirmed:
                    entry["sis"] = {"search": result, "date": date_of(fp)}
                elif (old.get("sis") or {}).get("search") == result and old["sis"].get("date") == date_of(fp):
                    entry["sis"] = old["sis"]
                mem[key] = entry
            with self.__dict__.setdefault("_check_memory_lock", threading.Lock()):
                # Scans moved or deleted. A folder that can't be reached now (a network
                # or USB drive) keeps its entries for 60 days.
                stale = time.strftime("%Y-%m-%d", time.localtime(time.time() - 60 * 86400))
                for k in [k for k in mem if not os.path.exists(k)
                          and (os.path.isdir(os.path.dirname(k))
                               or str(mem[k].get("when", ""))[:10] < stale)]:
                    del mem[k]
                tmp = self._check_memory_path() + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump({"version": 1, "files": mem}, fh, indent=1)
                os.replace(tmp, self._check_memory_path())
        except Exception as e:
            self.log(f"Note: what Check Files found could not be saved for next time ({e}).")

    def _forget_check_results(self):
        """Clear History: forget what every earlier Check Files found."""
        with self.__dict__.setdefault("_check_memory_lock", threading.Lock()):
            n = len(self.__dict__.get("_check_memory_data") or {})
            self._check_memory_data = {}
            try:
                if os.path.exists(self._check_memory_path()):
                    if not n:
                        try:
                            with open(self._check_memory_path(), encoding="utf-8") as f:
                                n = len((json.load(f) or {}).get("files") or {})
                        except Exception:
                            pass
                    os.remove(self._check_memory_path())
            except OSError as e:
                self.log(f"⚠ Could not remove what earlier Check Files found: {e}")
            self.__dict__.pop("_preread", None)
        return n
