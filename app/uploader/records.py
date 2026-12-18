"""Records mode: the 3-file upload for one patient and the batch run."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)


class RecordsMixin:
    
    def upload_patient_files(self, mrn, demo_file, insurance_file, records_file, date_of_service=None):
        """Upload three files for a patient using Selenium - following exact workflow"""
        self._last_dob_conflict = None     # set again only if THIS patient's row is refused
        try:
            if not self.driver:
                raise Exception("Browser not open")
            
            wait = WebDriverWait(self.driver, 15)
            self._last_failure_hint = ""
            self._dismiss_blockers()
            
            # Step 1: Click on search box and clear any previous search term.
            # Using Ctrl+A → Delete fires proper Angular input events; JS value=''
            # does not, which can cause the old search term to bleed into the model.
            self.log(f"    Step 1: Clicking search box...")
            search_box = self._click_search_box(wait)
            search_box.send_keys(Keys.CONTROL + 'a')
            search_box.send_keys(Keys.DELETE)

            # Step 2: Enter MRN number
            self.log(f"    Step 2: Entering MRN {mrn}...")
            search_box.send_keys(mrn)
            
            # Step 3: Select the patient profile from dropdown
            self.log(f"    Step 3: Selecting patient profile...")
            if not self._click_search_result(wait, mrn, dob=self._facesheet_dob(demo_file, mrn)):
                if self.__dict__.get("_last_dob_conflict"):
                    raise Exception(self._last_failure_hint)
                if "no visible patient" in (getattr(self, "_last_failure_hint", "") or ""):
                    self._last_failure_hint = (
                        f"SIS found NO patient with MRN {mrn}. Retrying the same number will "
                        f"fail again — check the MRN on the scan and type the correct one.")
                raise Exception(f"Could not uniquely select a patient for MRN {mrn}")

            # Wait for the Attachments button to appear — confirms patient page loaded
            self._wait_chart(EC.element_to_be_clickable(
                (By.XPATH, "//div[@ng-click='CaseDetailsCtrl.attachmentsClick()']")))
            if self._chart_conflicts_with_mrn(mrn):
                raise Exception(f"Open chart does not match MRN {mrn}")

            # Step 4: Attachments on the case that matches the printed date.
            # The file name is the scan day and is never used. With no printed
            # date, open the most recent case instead of stopping.
            self.log(f"    Step 4: Opening Attachments section...")
            target_date = date_of_service
            matched_panel = None
            if target_date:
                matched_panel = self._find_panel_by_date(target_date)
                if matched_panel:
                    self.log(f"    Step 4: Matched case panel for date {target_date}")
                else:
                    self._log_open_panel_dates()
                    raise Exception(
                        f"No case dated {target_date}. Refusing to upload into a different case."
                    )
            else:
                matched_panel, target_date = self._most_recent_case_panel()
                if not matched_panel:
                    raise Exception(
                        "Date of service unknown and no case is on screen."
                    )
                self.log(
                    f"    Step 4: No printed Date of Service — opening the most recent case {target_date}"
                )
            self._open_case_attachments(matched_panel)

            # Attachments that an earlier attempt already put on THIS case for THIS
            # MRN are skipped, so a retry never creates duplicates in the chart.
            prior = self._uploaded_parts.get(demo_file)
            if prior and (prior["mrn"] != mrn or prior["date"] != target_date):
                self.log(
                    f"    ⚠ An earlier attempt already uploaded "
                    f"{', '.join(sorted(prior['types']))} to MRN {prior['mrn']}, case {prior['date']}. "
                    f"This attempt targets MRN {mrn}, case {target_date} — uploading all files here."
                )
                prior = None
            if prior is None:
                prior = {"mrn": mrn, "date": target_date, "types": set()}
                self._uploaded_parts[demo_file] = prior

            # Un-Sign Department only when something is left to upload: a retry whose
            # three files all went to this case already (closing failed, say) must not
            # leave a signed department unsigned.
            if len(prior["types"]) >= 3:
                self.log("    Step 4b: all three files are on this case from an earlier attempt — "
                         "not un-signing the department")
            else:
                # Step 4b: Click "Un-Sign Department" if present. The page is loaded now,
                # so a short look is enough (on a live run the button showed 0.13 s
                # after the page was ready); waiting 5 s for a missing button cost 5 s
                # on every patient whose department isn't signed.
                self.log(f"    Step 4b: Checking for \'Un-Sign Department\' button...")
                try:
                    unsign_btn = WebDriverWait(self.driver, 0.4, poll_frequency=0.05).until(
                        EC.element_to_be_clickable((By.ID, "router_unsigndep_btn"))
                    )
                    unsign_btn.click()
                    self.log(f"    Step 4b: \'Un-Sign Department\' found, clicking Yes on prompt...")
                    yes_btn = WebDriverWait(self.driver, 5).until(
                        EC.element_to_be_clickable((By.ID, "unsign_yes_btn"))
                    )
                    yes_btn.click()
                    # Done once the Yes box and the Un-Sign button are gone (was a fixed 1 s).
                    def _unsigned():
                        return not any(el.is_displayed() for el in
                                       self.driver.find_elements(By.ID, "unsign_yes_btn")
                                       + self.driver.find_elements(By.ID, "router_unsigndep_btn"))
                    took = self._wait_until(_unsigned, 1.0, settle=0.3)
                    self.log(f"    Step 4b: Un-Sign Department completed ({took:.1f}s).")
                except TimeoutException:
                    self.log(f"    Step 4b: \'Un-Sign Department\' not present, skipping.")

            uploads = [
                ("Steps 5-9",   demo_file,      "Facesheet + receipt"),
                ("Steps 10-14", insurance_file, "ID + Insurance Cards"),
                ("Steps 15-19", records_file,   "Medical Record"),
            ]
            # Duplicate guard: a row already showing this scan's file name AND type
            # means it is on the case already (e.g. history was cleared and re-run).
            existing_rows = self._attachment_rows_text()
            unconfirmed = prior.setdefault("unconfirmed", {})   # type -> its rows before Done
            for steps, path, att_type in uploads:
                if att_type in prior["types"]:
                    self.log(f"    {steps}: {att_type} was uploaded on an earlier attempt — skipping")
                    continue
                of_type = [r for r in existing_rows if att_type.lower() in r.lower()]
                if any(self._row_names_file(row, path) for row in of_type):
                    self.log(f"    {steps}: {os.path.basename(path)} is already attached to this "
                             f"case as {att_type} — not uploading it again")
                    prior["types"].add(att_type)
                    continue
                if att_type in unconfirmed and len(of_type) > unconfirmed[att_type]:
                    # An earlier attempt clicked Done but SIS was slow to list it: it is
                    # there now (one more row of this type than before that upload).
                    self.log(f"    {steps}: {att_type} from the earlier attempt shows up now — "
                             f"not uploading it again")
                    prior["types"].add(att_type)
                    unconfirmed.pop(att_type, None)
                    continue
                self.log(f"    {steps}: Uploading {att_type}...")
                try:
                    self.upload_single_attachment(path, att_type, wait, before=of_type)
                except Exception:
                    pend = self.__dict__.get("_unconfirmed_upload")
                    if pend and pend[0] == path and pend[1] == att_type:
                        unconfirmed[att_type] = pend[2]
                    raise
                unconfirmed.pop(att_type, None)
                prior["types"].add(att_type)

            # Safety: dismiss the Add Attachment panel if still open so the
            # search box is accessible for the next patient.
            self._dismiss_attachment_modal()

            # Optional: verify required files are present then sign department
            if self.auto_close_case.get():
                self.log(f"    Checking profile completeness before closing case...")
                is_complete, found, missing = self.check_profile_complete(wait)

                if found:
                    self.log(f"    Files found: {', '.join(sorted(found))}")

                # Only the op note attachment missing: the op note may be in SIS itself,
                # under Physician → Op Notes. A signed one there counts.
                op_note = None
                if not is_complete and set(missing) == {"Signed Op Note"}:
                    op_note = self._physician_op_note_signed(mrn, target_date)
                    if op_note:
                        is_complete = True

                if is_complete:
                    self.log("    ✓ Other required files present and the op note is signed in SIS — "
                             "attempting to close case" if op_note else
                             "    ✓ All required file types present — attempting to close case")
                    if self.sign_department(wait, mrn, target_date=target_date):
                        self._forget_unclosed(mrn, target_date)
                    else:
                        reason = getattr(self, "_last_sign_incomplete", None)
                        why = self.__dict__.get("_last_close_note")
                        if not reason:
                            # SIS said why (phase times, Specimen Results, its own
                            # message): kept as the reason, and not retried, since the
                            # same answer would come back. A plain error is retried.
                            self._note_unclosed(mrn, target_date, demo_file,
                                                why or "could not close (error)")
                            self.__dict__.setdefault("_close_why", {})[
                                (mrn, os.path.basename(demo_file))] = why
                            if not why:
                                self.__dict__.setdefault("_close_retry", []).append(
                                    (mrn, target_date, os.path.basename(demo_file)))
                        if reason:
                            self._incomplete_profiles.append(
                                (mrn, os.path.basename(demo_file), {reason})
                            )
                            self.log(
                                f"    ⚠ Incomplete case — NOT closed for MRN {mrn}. "
                                f"Missing: {reason}"
                            )
                        else:
                            self._close_case_failures.append((mrn, os.path.basename(demo_file)))
                else:
                    self.log(
                        f"    ⚠ Profile incomplete — NOT closing case for MRN {mrn}. "
                        f"Missing: {', '.join(sorted(missing))}"
                    )
                    self._incomplete_profiles.append((mrn, os.path.basename(demo_file), missing))
                    if set(missing) == {"Signed Op Note"}:
                        # Close Unclosed Cases checks again later (the op note may be
                        # signed by then) and closes it if it is.
                        self._note_unclosed(mrn, target_date, demo_file,
                                            "no signed op note yet" if op_note is False
                                            else self.__dict__.get("_op_note_why")
                                            or "no op note attachment")

            return True

        except TimeoutException as e:
            self.log(f"    ERROR: Timeout while uploading for MRN {mrn}: {error_detail(e)}")
            self._note_failure(f"records upload MRN {mrn}")
            return False
        except Exception as e:
            self.log(f"    ERROR: Upload failed for MRN {mrn}: {short_error(e)}")
            self.log(f"    Where: {short_trace()}")
            self._note_failure(f"records upload MRN {mrn}")
            return False

    def _ask_uneven_files(self, count):
        """Records needs 3 scans per patient, in order. Main thread. True = go on."""
        return messagebox.askyesno(
            "Files don't come in threes",
            f"This folder has {count} scans, which is not a multiple of 3.\n\n"
            "Records expects 3 scans per patient, in order: facesheet, insurance cards, "
            "medical record. A missing or extra scan shifts every patient after it, so "
            "their files would go to the wrong chart.\n\n"
            "Check the folder first. Continue anyway?",
            icon="warning", default="no")

    def process_batch(self):
        """Main processing function"""
        finished = False
        _eta_stop = None
        self._scan_mode = "Records"     # this run thread's mode, never read from the window
        try:
            if not self.batch_folder:
                self._ui(messagebox.showerror, "Error", "Please select a batch folder first")
                return
            
            if not self.driver:
                self._ui(messagebox.showerror, "Error", "Please open the browser first")
                return

            # Get sorted list of PDF files
            folder = self.batch_folder   # fixed for this run, even if Browse is used meanwhile
            pdf_files = sorted([f for f in os.listdir(folder) if f.lower().endswith('.pdf')])
            
            # Asked in Check Files already (before any reading), so not again here.
            if (len(pdf_files) % 3 != 0
                    and self.__dict__.get("_uneven_ok") != (folder, len(pdf_files))
                    and not self._ui_wait(self._ask_uneven_files, len(pdf_files))):
                return
            
            run = self._next_run()
            self.log("")
            self._log_banner(f"RUN {run}  ·  Records  ·  {os.path.basename(folder)}  ·  "
                             f"{len(pdf_files) // 3} patient(s)  ·  started {time.strftime('%H:%M')}")

            # Test mode: only the first patient not uploaded yet
            test_run = bool(self.test_mode.get())   # read once: Settings may change meanwhile
            if test_run:
                pdf_files = self._first_not_done(folder, pdf_files, 3)
                self.log("="*60)
                self.log("TEST MODE: Processing only the first patient not uploaded yet")
                self.log("="*60)
            
            num_patients = len(pdf_files) // 3
            self._ui(self.progress_bar.configure, maximum=num_patients, value=0)
            
            successful = 0
            skipped_patients = []   # (patient_num, filename) — already processed
            user_skipped = []       # (patient_num, filename, mrn) — skipped by user during retry
            failed_upload_items = []  # (patient_num, mrn, demo_file, insurance_file, records_file, date_of_service)
            mrn_failed_files = []   # (patient_num, filename)
            self._close_case_failures = []   # (mrn, filename) — sign_department returned False
            self._close_why = {}             # (mrn, filename) -> why SIS kept it open, if it said
            self._close_retry = []           # (mrn, case date, filename) — closing failed with an error
            self._incomplete_profiles = []   # (mrn, filename, missing_set) — profile missing required files
            failure_hints = {}               # demo_file -> why THIS patient failed (shown in its retry box)
            dob_refused = set()              # demo_file whose last try was refused on the facesheet's DOB
            leftover = []                    # scans after the last full group of 3
            auto_retried_ok = 0              # failed once, worked on the automatic retry
            self._uploaded_parts = {}
            batch_start_time = time.time()
            self._timing_begin()

            # Per-second ETA countdown thread
            _eta_stop = threading.Event()
            threading.Thread(target=self._run_eta_countdown, args=(_eta_stop,), daemon=True).start()
            # Recent runs' time per patient to start with; this run's own as it goes.
            avg_secs = float(self._learned_secs("Records") or self.est_secs_per_patient.get())
            total_elapsed = 0.0
            patients_timed = 0

            def live():
                """The counts under the progress bar."""
                self._ui(self._show_counts, successful,
                         len(failed_upload_items) + len(mrn_failed_files),
                         len(skipped_patients) + len(user_skipped))

            reached = 0
            # Process in groups of 3. Scans left over after the last full group (a
            # count that isn't a multiple of 3, which you chose to go on with) are
            # not a patient: they are listed in the summary, not uploaded.
            leftover = pdf_files[num_patients * 3:]
            for i in range(0, num_patients * 3, 3):
                if not self.processing:
                    self.log(self.__dict__.pop("_stop_reason", "") or "Processing stopped by user")
                    break

                patient_num = (i // 3) + 1
                reached = patient_num
                live()
                patients_left = num_patients - (patient_num - 1)
                self._eta_countdown_secs = int(avg_secs * patients_left)
                self._eta_prefix = f"Patient {patient_num}/{num_patients}"
                self._ui(self.progress_bar.configure, value=patient_num)
                self._ui(self._set_title_progress, f"{patient_num}/{num_patients}")
                
                demo_file = os.path.join(folder, pdf_files[i])
                insurance_file = os.path.join(folder, pdf_files[i+1]) if i+1 < len(pdf_files) else None
                records_file = os.path.join(folder, pdf_files[i+2]) if i+2 < len(pdf_files) else None
                
                if not all([demo_file, insurance_file, records_file]):
                    self.log(f"WARNING: Incomplete file set for patient {patient_num}")
                    continue

                # Skip if already uploaded in a previous run
                if demo_file in self._processed_files:
                    self.log(f"  ↷ Patient {patient_num} already processed ({pdf_files[i]}) — skipping")
                    skipped_patients.append((patient_num, pdf_files[i]))
                    continue
                if self.check_files_complete and demo_file in self._check_left_out:
                    self.log(f"  ↷ Patient {patient_num} skipped in Check Files (SIS check) — leaving it out")
                    user_skipped.append((patient_num, pdf_files[i], "skipped in Check Files"))
                    continue

                self.log(f"\n{'='*60}")
                self.log(f"PATIENT {patient_num}/{num_patients}  ·  run {run}")
                self.log(f"{'='*60}")
                self.log(f"  Demographics: {pdf_files[i]}")
                self.log(f"  Insurance: {pdf_files[i+1]}")
                self.log(f"  Records: {pdf_files[i+2]}")
                
                # Extract MRN — use pre-scanned cache if Check Files was run
                date_of_service = None
                if self.check_files_complete and demo_file in self.mrn_cache:
                    mrn = self.mrn_cache[demo_file]
                    date_of_service = self.dos_cache.get(demo_file)
                    self.log(f"  ✓ MRN from pre-scan cache: {mrn}")
                    if date_of_service:
                        self.log(f"  ✓ Date of Service from cache: {date_of_service}")
                    else:
                        self.log(f"  ⚠ Date of Service not in cache — will open the most recent case")
                else:
                    self.log(f"  Extracting MRN from demographics file...")
                    mrn = self.extract_mrn_from_pdf(demo_file)
                    date_of_service = self._extract_date_of_service()
                    self._record_ocr_debug(demo_file, mrn, date_of_service)
                    self._note_ocr_read(demo_file, mrn, date_of_service)
                    if date_of_service:
                        self.log(f"  ✓ Date of Service: {date_of_service}")
                    else:
                        self.log(f"  ⚠ Date of Service not found — will open the most recent case")

                if not mrn:
                    self.log(f"  ✗ ERROR: Could not extract MRN from demographics file")
                    self.log(f"  TIP: Run 'Check Files' first to pre-scan and fix MRN issues")
                    mrn_failed_files.append((patient_num, pdf_files[i]))
                    self._note_outcome(demo_file, "failed", note="Run: OCR found no MRN")
                    continue

                self.log(f"  ✓ MRN: {mrn}")
                self._session_log(f"MRN: {mrn}  —  {pdf_files[i]}")

                # Upload files
                self.log(f"  Starting upload process...")
                patient_start = time.time()
                if self.upload_patient_files(mrn, demo_file, insurance_file, records_file, date_of_service=date_of_service):
                    self.log(f"  ✓✓✓ Successfully uploaded all files for patient {patient_num}")
                    self._mark_processed(demo_file)
                    self._save_replay(demo_file, mrn, date_of_service)
                    successful += 1
                else:
                    self.log(f"  ✗✗✗ Upload failed for patient {patient_num} — queued for retry")
                    failed_upload_items.append((patient_num, mrn, demo_file, insurance_file, records_file, date_of_service))
                    failure_hints[demo_file] = getattr(self, "_last_failure_hint", "") or ""
                    if self.__dict__.get("_last_dob_conflict"):
                        dob_refused.add(demo_file)
                    self._note_fix(demo_file, f"Run: upload with MRN {mrn} failed"
                                              + (f": {failure_hints[demo_file]}" if failure_hints[demo_file] else ""))
                    self._stop_if_browser_gone()

                # Update running average from actual elapsed time
                patient_elapsed = time.time() - patient_start
                total_elapsed += patient_elapsed
                patients_timed += 1
                avg_secs = total_elapsed / patients_timed
                self._ui(self.est_secs_per_patient.set, int(round(avg_secs)))

                # Reset countdown for remaining patients
                patients_left = num_patients - patient_num
                self._eta_countdown_secs = int(avg_secs * patients_left)
                self._eta_prefix = f"Patient {patient_num}/{num_patients} done"

                # Pause between patients if configured
                pause = self._pause_secs()
                if pause > 0 and i + 3 < len(pdf_files):  # Don't pause after last patient
                    self.log(f"  Pausing for {pause} seconds before next patient...")
                    for p_remaining in range(pause, 0, -1):
                        if not self.processing:
                            break
                        self._eta_prefix = f"Next patient in {p_remaining}s"
                        time.sleep(1)
            
            live()
            # ── Automatic retry: every failed upload once more, without asking ──
            # Most failures are SIS being slow for a moment. Only the parts that
            # are still missing are uploaded again, so nothing is attached twice.
            if failed_upload_items and self.processing:
                self.log(f"\n{'='*60}")
                self.log(f"AUTOMATIC RETRY: {len(failed_upload_items)} failed upload(s), each tried "
                         f"once more  ·  run {run}")
                self.log(f"{'='*60}")
                self._ui(self._set_title_progress, "Retrying")
                still_failed = []
                for n, item in enumerate(failed_upload_items):
                    if not self.processing:
                        still_failed.extend(failed_upload_items[n:])
                        break
                    p_num, p_mrn, p_demo, p_ins, p_rec, p_dos = item
                    live()
                    if p_demo in dob_refused:
                        # The same MRN would be refused again: straight to you.
                        self.log(f"\n  Patient {p_num}: {os.path.basename(p_demo)} — not retried "
                                 f"automatically (MRN {p_mrn} is a patient with another DOB); "
                                 f"you'll be asked")
                        still_failed.append(item)
                        continue
                    self.log(f"\n  Automatic retry — Patient {p_num}: {os.path.basename(p_demo)} (MRN {p_mrn})")
                    if self.upload_patient_files(p_mrn, p_demo, p_ins, p_rec, date_of_service=p_dos):
                        self._note_fix(p_demo, "Automatic retry with the same MRN worked")
                        self._mark_processed(p_demo)
                        self._save_replay(p_demo, p_mrn, p_dos)
                        self.log(f"  ✓ Automatic retry worked for patient {p_num}")
                        successful += 1
                        auto_retried_ok += 1
                    else:
                        failure_hints[p_demo] = (getattr(self, "_last_failure_hint", "")
                                                 or failure_hints.get(p_demo, ""))
                        if self.__dict__.get("_last_dob_conflict"):
                            dob_refused.add(p_demo)
                        self.log(f"  ✗ Still failed — you'll be asked about it next")
                        self._note_fix(p_demo, "Automatic retry failed"
                                       + (f": {failure_hints[p_demo]}" if failure_hints[p_demo] else ""))
                        still_failed.append(item)
                        if self._stop_if_browser_gone():
                            still_failed.extend(failed_upload_items[n + 1:])
                            break
                failed_upload_items = still_failed

            live()
            # ── Retry phase: what is still failing goes to you ────────────────────
            if failed_upload_items and self.processing:
                self.log(f"\n{'='*60}")
                self.log(f"RETRY PHASE: {len(failed_upload_items)} upload(s) still failing, "
                         f"your input is needed  ·  run {run}")
                self.log(f"{'='*60}")
                self._ui(self._set_title_progress, "Retry – input needed")

                self._dialog_polling_active = True
                self._ui(self.root.after, 100, self._poll_mrn_requests)

                still_failed = []
                for i, (p_num, p_mrn, p_demo, p_ins, p_rec, p_dos) in enumerate(failed_upload_items):
                    if not self.processing:
                        still_failed.extend(failed_upload_items[i:])
                        break

                    fn = os.path.basename(p_demo)
                    current_mrn = p_mrn
                    live()
                    attempt = 0

                    while self.processing:
                        attempt += 1
                        self.log(f"\n  Retry (attempt {attempt}) — Patient {p_num}: {fn}")
                        hint = f"Upload failed. Previous MRN used: {current_mrn}"
                        extra = failure_hints.get(p_demo, "")
                        if extra:
                            hint = hint + "\n\n" + extra
                        self._mrn_request_q.put((fn, p_demo, hint, current_mrn, "Retry Failed Upload"))
                        response = self._mrn_response_q.get()
                        # You were shown that SIS has this MRN with another DOB, and answered:
                        # the facesheet's DOB no longer blocks it. Any other failure keeps the check.
                        if p_demo in dob_refused and response and response != "__STOP__":
                            self.__dict__.get("dob_cache", {}).pop(p_demo, None)
                            dob_refused.discard(p_demo)

                        if response == "__STOP__":
                            self.log("  — Retry stopped by user")
                            self.processing = False
                            # This patient with the MRN last tried (maybe one you typed).
                            still_failed.append((p_num, current_mrn, p_demo, p_ins, p_rec, p_dos))
                            still_failed.extend(failed_upload_items[i + 1:])
                            self._dialog_polling_active = False
                            failed_upload_items = still_failed
                            break

                        if response is None:
                            self.log(f"  — Skipped (marked as processed)")
                            self._mark_processed(p_demo)
                            user_skipped.append((p_num, os.path.basename(p_demo), current_mrn))
                            self._note_outcome(p_demo, "skipped", note="Retry: you chose Skip")
                            break

                        self._note_fix(p_demo, f"Retry: you typed MRN {response}"
                                       + (" (same as before)" if response == current_mrn else ""), response)
                        current_mrn = response
                        self.log(f"  Retrying with MRN: {current_mrn}...")
                        if self.upload_patient_files(current_mrn, p_demo, p_ins, p_rec, date_of_service=p_dos):
                            self._mark_processed(p_demo)
                            self._save_replay(p_demo, current_mrn, p_dos)
                            self.log(f"  ✓ Retry successful for patient {p_num}")
                            successful += 1
                            break
                        else:
                            failure_hints[p_demo] = getattr(self, "_last_failure_hint", "") or ""
                            if self.__dict__.get("_last_dob_conflict"):
                                dob_refused.add(p_demo)
                            self.log(f"  ✗ Still failed — prompting again...")
                            self._note_fix(p_demo, "Retry failed" + (f": {failure_hints[p_demo]}" if failure_hints[p_demo] else ""))
                            self._stop_if_browser_gone()   # Chrome closed: the loop ends; signed out: waits
                    else:
                        # Main Stop pressed mid-retry: keep this patient in the failed list.
                        still_failed.append((p_num, current_mrn, p_demo, p_ins, p_rec, p_dos))
                        continue
                    # propagate __STOP__ break out of the outer for loop
                    if response == "__STOP__":
                        break

                self._dialog_polling_active = False
                failed_upload_items = still_failed

            live()
            self._retry_failed_closes()

            live()
            if patients_timed:
                self._learn_secs("Records", total_elapsed / patients_timed, patients_timed)
            # Stop the countdown thread and clear the display
            _eta_stop.set()
            self._eta_countdown_secs = 0
            self._eta_prefix = ""

            for item in failed_upload_items:
                self._note_outcome(item[2], "failed")
            self._report_ocr_debug_after_run()
            self._timing_report()

            # Summary
            elapsed = time.time() - batch_start_time
            mins, secs = divmod(int(elapsed), 60)
            time_str = f"{mins}m {secs}s" if mins else f"{secs}s"
            total_failed = len(failed_upload_items) + len(mrn_failed_files)

            self.log(f"\n{'='*60}")
            self.log(f"PROCESSING COMPLETE")
            self.log(f"{'='*60}")
            self.log(f"Time taken:             {time_str}")
            self.log(f"Patients in folder:     {num_patients}")
            if leftover:
                self.log(f"Not uploaded:           {len(leftover)} scan(s) left over after the last "
                         f"group of 3: {', '.join(leftover)}")
            self.log(f"Already processed:      {len(skipped_patients)} (skipped)")
            self.log(f"Successful:             {successful}"
                     + (f" ({auto_retried_ok} after an automatic retry)" if auto_retried_ok else ""))
            self.log(f"Failed:                 {total_failed}")
            self.log(f"Skipped by user:        {len(user_skipped)}")
            self.log(f"Close case failures:    {len(self._close_case_failures)}")
            self.log(f"Incomplete profiles:    {len(self._incomplete_profiles)}")

            if skipped_patients:
                self.log(f"\nAlready processed (skipped):")
                for p_num, fn in skipped_patients:
                    self.log(f"  • Patient {p_num}: {fn}")

            if user_skipped:
                self.log(f"\nSkipped by user during retry:")
                for p_num, fn, mrn in user_skipped:
                    self.log(f"  • Patient {p_num}: {fn}  (MRN used: {mrn})")

            if failed_upload_items:
                self.log(f"\nFailed uploads (after retries):")
                for p_num, p_mrn, p_demo, p_ins, p_rec, p_dos in failed_upload_items:
                    self.log(f"  • Patient {p_num}: {os.path.basename(p_demo)}  (MRN: {p_mrn})")

            if mrn_failed_files:
                self.log(f"\nCould not extract MRN:")
                for p_num, fn in mrn_failed_files:
                    self.log(f"  • Patient {p_num}: {fn}")

            if self._close_case_failures:
                self.log(f"\nClose case did not succeed:")
                for mrn, fn in self._close_case_failures:
                    self.log(f"  • {fn}  (MRN: {mrn} )")

            if self._incomplete_profiles:
                self.log(f"\nIncomplete profiles (case NOT closed):")
                for mrn, fn, missing in self._incomplete_profiles:
                    self.log(f"  • {fn}  (MRN: {mrn} )  —  Missing: {', '.join(sorted(missing))}")

            self.log(f"{'='*60}")

            # Write failed/skipped lists to session log
            any_issues = user_skipped or failed_upload_items or mrn_failed_files or self._close_case_failures or self._incomplete_profiles
            if any_issues:
                self._session_log("--- END OF RUN SUMMARY ---")
            for p_num, fn, mrn in user_skipped:
                self._session_log(f"SKIPPED (user, retry): Patient {p_num} {fn}  MRN={mrn}")
            for p_num, fn in mrn_failed_files:
                self._session_log(f"FAILED (no MRN): Patient {p_num} {fn}")
            for p_num, p_mrn, p_demo, p_ins, p_rec, p_dos in failed_upload_items:
                self._session_log(f"FAILED (upload): Patient {p_num} {os.path.basename(p_demo)}  MRN={p_mrn}")
            for mrn, fn in self._close_case_failures:
                self._session_log(f"CLOSE CASE FAILED: {fn}  MRN={mrn}")
            for mrn, fn, missing in self._incomplete_profiles:
                self._session_log(f"INCOMPLETE PROFILE: {fn}  MRN={mrn}  Missing={', '.join(sorted(missing))}")

            if test_run:
                self.log("\nTEST MODE completed successfully!")
                self.log("If everything worked, disable Test Mode to process all patients.")

            stopped = not self.processing
            rows = []
            for p_num, p_mrn, p_demo, p_ins, p_rec, p_dos in failed_upload_items:
                rows.append(("Upload failed", os.path.basename(p_demo),
                             f"Patient {p_num} · MRN {p_mrn}", failure_hints.get(p_demo, ""), p_demo))
            for p_num, fn in mrn_failed_files:
                rows.append(("No MRN", fn, f"Patient {p_num}", "Could not read the MRN",
                             os.path.join(folder, fn)))
            for p_num, fn, mrn in user_skipped:
                rows.append(("Skipped by you", fn, f"Patient {p_num} · MRN {mrn}",
                             "Marked processed during retry", os.path.join(folder, fn)))
            for mrn, fn in self._close_case_failures:
                why = self.__dict__.get("_close_why", {}).get((mrn, fn))
                rows.append(("Case not closed", fn, f"MRN {mrn}",
                             ("Left open: " + why) if why else "Close case did not succeed",
                             os.path.join(folder, fn)))
            for mrn, fn, missing in self._incomplete_profiles:
                rows.append(("Incomplete profile", fn, f"MRN {mrn}",
                             "Missing: " + ", ".join(sorted(missing)), os.path.join(folder, fn)))
            counts = [("Successful", successful),
                      ("Worked on the automatic retry", auto_retried_ok),
                      ("Failed", total_failed),
                      ("Skipped by you", len(user_skipped)),
                      ("Case not closed", len(self._close_case_failures)),
                      ("Incomplete profiles", len(self._incomplete_profiles)),
                      ("Already processed earlier", len(skipped_patients)),
                      ("Not reached (stopped)", num_patients - reached)]
            note = "Test mode: only one patient was processed (the first not uploaded yet)." if test_run else ""
            self._log_banner(f"END OF RUN {run}  ·  finished {time.strftime('%H:%M')}  ·  took {time_str}"
                             + ("  ·  stopped" if stopped else ""))
            self.log("")
            finished = True
            self._ui(self.progress_var.set, "Stopped" if stopped else "Complete")
            self._ui(self._show_run_results, "Records", time_str, counts, rows, stopped, note,
                     not_reached=num_patients - reached, unit="patient")
            
        except Exception as e:
            self.log(f"CRITICAL ERROR: {short_error(e)}")
            self.log(f"    Where: {short_trace()}")
            self._log_file_only(traceback.format_exc())
            self._ui(messagebox.showerror, "Error", f"Critical error:\n{short_error(e)}")
        finally:
            if _eta_stop:
                _eta_stop.set()
            self.processing = False
            self._ui(self._set_processing_state, False)
            if not finished:
                self._ui(self._set_title_progress, None)
