"""Pathology mode: one specimen report per patient and the batch run."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)


class PathologyMixin:

    def process_path_patient(self, file_path, search_string, wait, date_collected=None):
        """Full specimen-result upload workflow for one patient file."""
        step = "?"
        self._current_search_string = search_string
        try:
            self._last_failure_hint = ""
            self._dismiss_blockers()
            # Step 1: Clear and fill search box
            step = "1 (search box)"
            self.log(f"    Step 1: Searching for '{search_string}'...")
            search_box = self._click_search_box(wait)
            search_box.send_keys(Keys.CONTROL + 'a')
            search_box.send_keys(Keys.DELETE)
            search_box.send_keys(search_string)

            # Step 2: Select patient from dropdown
            step = "2 (patient dropdown)"
            self.log(f"    Step 2: Selecting patient...")
            if not self._click_search_result(wait, search_string):
                hint = getattr(self, "_last_failure_hint", "")
                # Only when NOBODY came up. Several rows is a different problem.
                if not ("no visible patient" in hint
                        and self._path_search_by_last_name(wait, search_string)):
                    if "no visible patient" in hint:
                        hint = (f"SIS found NO patient for '{search_string}' (it also tried the "
                                f"last name + DOB). Retrying the same text will fail again — "
                                f"fix the spelling of the name or DOB, or type the Patient ID / "
                                f"chart number instead.")
                    self._last_failure_hint = hint
                    raise Exception(f"Could not uniquely select a patient for '{search_string}'")

            # Wait until patient page is loaded (at least one case panel present)
            step = "2b (patient page load)"
            self._wait_chart(EC.presence_of_element_located(
                (By.CSS_SELECTOR, ".panel-default.ng-isolate-scope")))
            # Let Angular finish drawing every case panel: done once their number
            # holds steady for 0.25 s (was always 0.5 s; never longer than that).
            self._settle_case_panels()
            if self._chart_conflicts_with_dob(search_string):
                raise Exception("Open chart does not match the report's date of birth")

            # Step 3: date-matched panel. The date is the one printed on the
            # report. The file name is the scan day and is never used.
            # With no readable date, _pick_case_without_date works it out.
            step = "3 (Specimen Results)"
            self.log(f"    Step 3: Selecting case panel and opening Specimen Results...")
            best_panel = None
            if date_collected:
                best_panel = self._find_panel_by_date(date_collected, closest_fallback=True)
                if not best_panel:
                    self._log_open_panel_dates()
                    raise Exception(
                        f"No case within 7 days of {date_collected}. Not opening a different case."
                    )
                self.log(f"    Step 3: Using date-matched panel for {date_collected}")
            else:
                # No readable collected date: work out the case from the chart.
                best_panel = self._pick_case_without_date(file_path)
                if best_panel is None:
                    self._log_open_panel_dates()
                    raise Exception("No collected date and no case on screen that fits.")
            if best_panel is not None:
                panel_body = best_panel.find_elements(By.CSS_SELECTOR, ".panel-collapse")
                is_collapsed = (
                    bool(best_panel.find_elements(By.CSS_SELECTOR, "i.case-expand-icon.glyphicon-plus"))
                    or (panel_body and "in" not in (panel_body[0].get_attribute("class") or "").split())
                )
                if is_collapsed:
                    self.log(f"    Step 3: Expanding collapsed case panel...")
                    toggle = best_panel.find_element(By.CSS_SELECTOR, "a.accordion-toggle")
                    self.driver.execute_script("arguments[0].click();", toggle)
                    # Wait until the panel's Specimen Results button shows (was a fixed 1 s).
                    spec_xpath = (".//div[contains(@class,'task-panel-text') "
                                  "and contains(text(),'Specimen Results')]")
                    def _spec_shown(_d):
                        return any(el.is_displayed()
                                   for el in best_panel.find_elements(By.XPATH, spec_xpath))
                    try:
                        WebDriverWait(self.driver, 3, poll_frequency=0.1,
                                      ignored_exceptions=(StaleElementReferenceException,)
                                      ).until(_spec_shown)
                        time.sleep(0.2)   # let the open animation finish
                    except TimeoutException:
                        time.sleep(0.5)

            already_open = bool(self.driver.find_elements(By.ID, "sr_add_attachment_btn"))
            if already_open and best_panel is not None \
                    and self._specimen_results_case(best_panel) == "other":
                # SIS kept Specimen Results open from another case of this patient.
                # Clicking this case's button opens this case's (it isn't the one open).
                self.log("    Step 3: Specimen Results is open on another case — opening this case's")
                already_open = False
            if already_open:
                self.log(f"    Step 3: Specimen Results panel already open — skipping toggle")
            else:
                if best_panel:
                    spec_btn = best_panel.find_element(
                        By.XPATH,
                        ".//div[contains(@class,'task-panel-text') and contains(text(),'Specimen Results')]"
                    )
                else:
                    spec_btn = self.driver.find_element(
                        By.XPATH,
                        "//div[contains(@class,'task-panel-text') and contains(text(),'Specimen Results')]"
                    )
                self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", spec_btn)
                self.driver.execute_script("arguments[0].click();", spec_btn)
                # Wait for the Specimen Results view's Add Attachment button (was a
                # fixed 1 s), then a moment for its report list to finish drawing.
                try:
                    WebDriverWait(self.driver, 8, poll_frequency=0.1).until(
                        EC.visibility_of_element_located((By.ID, "sr_add_attachment_btn")))
                except TimeoutException:
                    pass   # Step 4 waits for it again and reports the problem
                time.sleep(0.3)

            # Retry of a report that already reached the chart (Done was clicked on
            # an earlier attempt, only Reviewed failed): do not upload it a second time.
            prior = self._path_uploaded.get(file_path)
            if prior and not prior.get("seen", True) and prior["search"] == search_string:
                # The earlier attempt saw no new Reviewed button after Done. One more
                # than before now: it landed since. Otherwise it did not: upload again.
                self._scroll_specimen_lists()
                if self._reviewed_button_count() > prior["before"]:
                    prior["seen"] = True
                else:
                    self.log("    The earlier attempt's report never showed up in the chart — "
                             "uploading it again")
                    self._path_uploaded.pop(file_path, None)
                    prior = None
            if prior and prior["search"] != search_string:
                self.log(
                    f"    ⚠ An earlier attempt already uploaded this report to the patient "
                    f"found by '{prior['search']}'. Uploading it to this patient as well."
                )
                self.__dict__.setdefault("_path_also_attached", {})[file_path] = prior["search"]
                prior = None
            if prior:
                step = "7 (Reviewed — report uploaded on an earlier attempt)"
                self.log("    Steps 4-6: Report was uploaded on an earlier attempt — not uploading it again")
                if self._click_reviewed_for_file(file_path, allow_last_guess=False):
                    self.log("    ✓ Specimen result reviewed")
                    return True
                if self._reviewed_miss == "ambiguous":
                    self._last_failure_hint = (
                        "This report was already uploaded on an earlier attempt. Several reports "
                        "have a Reviewed button and none names this file. Mark it Reviewed by "
                        "hand, then click Skip. (Retry would not upload it again.)"
                    )
                    self._note_failure(step)
                    return False
                # No Reviewed button anywhere: the earlier upload did not land.
                self.log("    No Reviewed button for the earlier upload — it did not land. Uploading again.")
                self._path_uploaded.pop(file_path, None)

            # Duplicate guard: this report's file name already in the Specimen
            # Results list means it was uploaded before. Do not upload it again.
            if self._specimen_list_names_file(file_path):
                self.log(f"    Steps 4-6: {os.path.basename(file_path)} is already in this case's "
                         f"Specimen Results — not uploading it again")
                step = "7 (Reviewed — report already in the chart)"
                if self._click_reviewed_for_file(file_path, allow_last_guess=False):
                    self.log("    ✓ Specimen result reviewed")
                elif self._reviewed_miss == "none":
                    self.log("    ✓ No Reviewed button left — it was already reviewed")
                else:
                    self._last_failure_hint = (
                        "This report is already in the chart, but several reports have a "
                        "Reviewed button and none names this file. Mark it Reviewed by hand, "
                        "then click Skip.")
                    self._note_failure(step)
                    return False
                return True

            # Step 4: Click "Add Attachment" (specimen results version).
            step = "4 (Add Attachment)"
            self.log(f"    Step 4: Clicking Add Attachment...")
            add_btn = wait.until(EC.presence_of_element_located((By.ID, "sr_add_attachment_btn")))
            # How many Reviewed buttons exist before this upload. After Done, Step 7
            # waits for one more to appear, so it never acts on an older report.
            self._scroll_specimen_lists()
            reviewed_before = self._reviewed_button_count()
            self._scroll_into_panel(add_btn)
            time.sleep(0.15)
            self.driver.execute_script("arguments[0].click();", add_btn)
            # Wait for the upload dialog to open (was a fixed 1.5 s).
            try:
                WebDriverWait(self.driver, 5, poll_frequency=0.1).until(
                    EC.visibility_of_element_located((By.CSS_SELECTOR, ".modal.in")))
                time.sleep(0.2)   # let the open animation finish
            except TimeoutException:
                time.sleep(0.5)

            # Step 5: Upload the file
            step = "5 (file input)"
            self.log(f"    Step 5: Uploading file...")
            file_input = wait.until(EC.presence_of_element_located((By.ID, "uploadBtn")))
            file_input.send_keys(file_path)

            # Wait for Done button to become enabled (file accepted)
            step = "5b (Done button enabled)"
            self.log(f"    Step 5: Waiting for upload to complete...")
            done_btn = wait.until(EC.element_to_be_clickable((By.ID, "add_attachment_save")))

            # Step 6: Click Done
            step = "6 (Done click / modal close)"
            self.log(f"    Step 6: Clicking Done...")
            done_btn.click()
            try:
                wait.until(EC.invisibility_of_element_located((By.CSS_SELECTOR, ".modal.in")))
            except TimeoutException:
                self.log(f"    Step 6: Modal close timeout — waiting 2s extra")
                time.sleep(2)

            # Wait for the new report's Reviewed button: the count must go up and
            # then hold steady briefly (was a fixed 1 s). If it never goes up within
            # 3 s, carry on as before — Step 7 still checks for a matching button.
            deadline = time.time() + 3
            grew_at = None
            last_scroll = 0
            while time.time() < deadline:
                if time.time() - last_scroll > 0.5:
                    self._scroll_specimen_lists()
                    last_scroll = time.time()
                now = self._reviewed_button_count()
                if now > reviewed_before:
                    if grew_at is None:
                        grew_at, grew_to = time.time(), now
                    elif now != grew_to:
                        grew_at, grew_to = time.time(), now
                    elif time.time() - grew_at >= 0.3:
                        break
                time.sleep(0.1)
            else:
                if grew_at is None:
                    self.log(f"    Step 6: New Reviewed button not seen yet — continuing")
                else:
                    self.log(f"    Step 6: New Reviewed button seen, the list still changing — continuing")
            seen = grew_at is not None

            # Done was clicked. Remember it so a retry doesn't upload a duplicate: with
            # a new Reviewed button seen, a retry only clicks Reviewed; without one, a
            # retry first counts the buttons again to tell whether it ever landed.
            self._path_uploaded[file_path] = {"search": search_string, "seen": seen,
                                              "before": reviewed_before}

            # Step 7: Reviewed — scroll to the new report and press it.
            # No Reviewed button means the upload did not finish. Without a new
            # button, only one whose row names this file is used (any other one
            # belongs to an older report).
            step = "7 (Reviewed button)"
            self.log(f"    Step 7: Clicking Reviewed...")
            if not self._click_reviewed_for_file(file_path, allow_last_guess=seen,
                                                 need_name=not seen and reviewed_before > 0):
                self.log("    ✗ No Reviewed button — this file is not complete")
                self._last_failure_hint = (
                    "The report was uploaded, but Reviewed could not be clicked. Retry clicks "
                    "Reviewed only (no second upload). If you mark it Reviewed by hand, click Skip."
                ) if seen else (
                    "No new report showed up in the chart after Done, so nothing was marked "
                    "Reviewed (an older report's button was left alone). Retry checks the chart "
                    "again and uploads the report once more if it isn't there."
                )
                self._note_failure(step)
                return False
            self.log("    ✓ Specimen result uploaded and reviewed")
            return True

        except TimeoutException as e:
            self.log(f"    ERROR: Timeout at Step {step}")
            self.log(f"    Detail: {error_detail(e)}")
            self._note_failure(step)
            return False
        except Exception as e:
            self.log(f"    ERROR: {short_error(e)}")
            self.log(f"    Where: {short_trace()}")
            self._note_failure(step)
            return False

    def process_path_batch(self):
        """Process all specimen result PDFs in the path folder."""
        finished = False
        _eta_stop = None
        self._scan_mode = "Pathology"     # this run thread's mode, never read from the window
        try:
            if not self.batch_folder:
                self._ui(messagebox.showerror, "Error", "Please select a batch folder first")
                return
            if not self.driver:
                self._ui(messagebox.showerror, "Error", "Please open the browser first")
                return

            folder = self.batch_folder   # fixed for this run, even if Browse is used meanwhile
            pdf_files = sorted([f for f in os.listdir(folder) if f.lower().endswith('.pdf')])
            if not pdf_files:
                self._ui(messagebox.showerror, "Error", "No PDF files found in the Path folder")
                return

            run = self._next_run()
            self.log("")
            self._log_banner(f"RUN {run}  ·  Pathology  ·  {os.path.basename(folder)}  ·  "
                             f"{len(pdf_files)} file(s)  ·  started {time.strftime('%H:%M')}")

            test_run = bool(self.test_mode.get())   # read once: Settings may change meanwhile
            if test_run:
                pdf_files = self._first_not_done(folder, pdf_files)
                self.log("=" * 60)
                self.log("TEST MODE: Processing only the first file not uploaded yet")
                self.log("=" * 60)

            total = len(pdf_files)
            self._ui(self.progress_bar.configure, maximum=total, value=0)
            successful = 0
            already_done_files = []   # filenames already processed (previous run)
            failed_path_items = []    # (file_path, filename, search_string, date_collected) — upload failures, retry-able
            skipped_path_files = []   # (filename) — OCR failed, user skipped (no search string)
            user_skipped_path = []    # (filename, search_string) — user skipped during retry
            left_out_path = []        # filenames left out in Check Files (SIS check)
            failure_hints = {}        # file_path -> why THIS file failed (shown in its retry box)
            auto_retried_ok = 0       # failed once, worked on the automatic retry
            self._no_date_picks = {}  # file_path -> case chosen without a readable date
            self._path_uploaded = {}
            self._path_also_attached = {}   # file_path -> search of the chart an earlier attempt used
            batch_start_time = time.time()
            self._timing_begin()

            # Per-second ETA countdown thread
            _eta_stop = threading.Event()
            threading.Thread(target=self._run_eta_countdown, args=(_eta_stop,), daemon=True).start()
            avg_secs = float(self._learned_secs("Pathology") or self.est_secs_per_patient.get())
            total_elapsed = 0.0
            files_timed = 0

            wait = WebDriverWait(self.driver, 15)

            self.log(f"Processing {total} specimen result file(s)")

            def live():
                """The counts under the progress bar."""
                self._ui(self._show_counts, successful, len(failed_path_items),
                         len(already_done_files) + len(user_skipped_path) + len(skipped_path_files)
                         + len(left_out_path))

            reached = 0
            for idx, filename in enumerate(pdf_files, 1):
                if not self.processing:
                    self.log(self.__dict__.pop("_stop_reason", "") or "Processing stopped by user")
                    break
                reached = idx
                live()

                file_path = os.path.join(folder, filename)
                files_left_now = total - (idx - 1)
                self._eta_countdown_secs = int(avg_secs * files_left_now)
                self._eta_prefix = f"File {idx}/{total}: {filename}"
                self._ui(self.progress_bar.configure, value=idx)
                self._ui(self._set_title_progress, f"{idx}/{total}")

                self.log(f"\n--- File {idx}/{total}: {filename}  ·  run {run}")

                # Skip if already uploaded in a previous run
                if file_path in self._processed_files:
                    self.log(f"  ↷ Already processed — skipping")
                    already_done_files.append(filename)
                    continue
                if self.check_files_complete and file_path in self._check_left_out:
                    self.log(f"  ↷ Skipped in Check Files (SIS check) — leaving it out")
                    left_out_path.append(filename)
                    continue

                # Use pre-scanned cache if Check Files was run, otherwise OCR now
                date_collected = None
                if self.check_files_complete and file_path in self.mrn_cache:
                    search_string = self.mrn_cache[file_path]
                    date_collected = self.date_collected_cache.get(file_path)
                    self.log(f"  ✓ Search string from pre-scan: {search_string}")
                    if date_collected:
                        self.log(f"  ✓ Date Collected from cache: {date_collected}")
                    else:
                        self.log(f"  ⚠ Date Collected not readable — the case will be worked out from the chart")
                else:
                    self.log(f"  Reading chart ID or name...")
                    search_string = self._pathology_search_from_pdf(file_path)
                    date_collected = self._extract_date_collected()
                    if getattr(self, "_structured_report_date", None):
                        self.report_date_cache[file_path] = self._structured_report_date
                    self._record_ocr_debug(file_path, search_string, date_collected)
                    self._note_ocr_read(file_path, search_string, date_collected)
                    self._write_ocr_debug()

                    if search_string:
                        self.log(f"  ✓ Search string: {search_string}")
                    else:
                        self.log(f"  ✗ Could not extract — requesting manual input...")
                        # Ask on the main thread (same dialog as Check Files): this gives
                        # the Open File button, and Stop really stops the run.
                        search_string = self._ask_user_from_worker(
                            filename, file_path, self._last_ocr_text_raw
                        )
                        if search_string == "__STOP__":
                            self.log("  — Stopped by user from the input dialog")
                            self.processing = False
                            reached = idx - 1      # this file is counted as not reached
                            break
                        if search_string:
                            self.log(f"  ✓ Search string (manual): {search_string}")
                            self._note_fix(file_path, f"Run: OCR found nothing. You typed: {search_string}",
                                           search_string)
                        else:
                            self.log(f"  — Skipped")
                            skipped_path_files.append(filename)
                            self._note_outcome(file_path, "skipped", note="Run: OCR found nothing. You chose Skip.")
                            continue

                    if date_collected:
                        self.log(f"  ✓ Date Collected: {date_collected}")
                    else:
                        self.log(f"  ⚠ Date Collected not readable — the case will be worked out from the chart")

                self._session_log(f"Search: {search_string}  —  {filename}")

                file_start = time.time()
                if self.process_path_patient(file_path, search_string, wait, date_collected=date_collected):
                    self._mark_processed(file_path)
                    self._save_replay(file_path, search_string, date_collected)
                    successful += 1
                else:
                    failed_path_items.append((file_path, filename, search_string, date_collected))
                    failure_hints[file_path] = getattr(self, "_last_failure_hint", "") or ""
                    self._note_fix(file_path, f"Run: '{search_string}' failed"
                                              + (f": {failure_hints[file_path]}" if failure_hints[file_path] else ""))
                    self._stop_if_browser_gone()

                # Update running average from actual elapsed time
                file_elapsed = time.time() - file_start
                total_elapsed += file_elapsed
                files_timed += 1
                avg_secs = total_elapsed / files_timed
                self._ui(self.est_secs_per_patient.set, int(round(avg_secs)))

                # Reset countdown for remaining files
                files_left = total - idx
                self._eta_countdown_secs = int(avg_secs * files_left)
                self._eta_prefix = f"File {idx}/{total} done"

                # Pause between files if configured
                pause = self._pause_secs()
                if pause > 0 and idx < total:
                    for p_remaining in range(pause, 0, -1):
                        if not self.processing:
                            break
                        self._eta_prefix = f"Next file in {p_remaining}s"
                        time.sleep(1)

            live()
            # ── Automatic retry: every failed file once more, without asking ──
            # A report that was already attached is not uploaded again (only
            # Reviewed is retried), so nothing is attached twice.
            if failed_path_items and self.processing:
                self.log(f"\n{'='*60}")
                self.log(f"AUTOMATIC RETRY: {len(failed_path_items)} failed upload(s), each tried "
                         f"once more  ·  run {run}")
                self.log(f"{'='*60}")
                self._ui(self._set_title_progress, "Retrying")
                still_failed = []
                for n, item in enumerate(failed_path_items):
                    if not self.processing:
                        still_failed.extend(failed_path_items[n:])
                        break
                    fp, fn, ss, dc = item
                    live()
                    self.log(f"\n  Automatic retry — {fn}: {ss}")
                    if self.process_path_patient(fp, ss, wait, date_collected=dc):
                        self._note_fix(fp, "Automatic retry with the same search worked")
                        self._mark_processed(fp)
                        self._save_replay(fp, ss, dc)
                        self.log(f"  ✓ Automatic retry worked")
                        successful += 1
                        auto_retried_ok += 1
                    else:
                        failure_hints[fp] = (getattr(self, "_last_failure_hint", "")
                                             or failure_hints.get(fp, ""))
                        self.log(f"  ✗ Still failed — you'll be asked about it next")
                        self._note_fix(fp, "Automatic retry failed"
                                       + (f": {failure_hints[fp]}" if failure_hints[fp] else ""))
                        still_failed.append(item)
                        if self._stop_if_browser_gone():
                            still_failed.extend(failed_path_items[n + 1:])
                            break
                failed_path_items = still_failed

            live()
            # ── Retry phase: what is still failing goes to you ────────────────────
            if failed_path_items and self.processing:
                self.log(f"\n{'='*60}")
                self.log(f"RETRY PHASE: {len(failed_path_items)} upload(s) still failing, "
                         f"your input is needed  ·  run {run}")
                self.log(f"{'='*60}")
                self._ui(self._set_title_progress, "Retry – input needed")

                self._dialog_polling_active = True
                self._ui(self.root.after, 100, self._poll_mrn_requests)

                still_failed = []
                for i, (fp, fn, ss, dc) in enumerate(failed_path_items):
                    if not self.processing:
                        still_failed.extend(failed_path_items[i:])
                        break

                    current_ss = ss
                    attempt = 0
                    live()

                    while self.processing:
                        attempt += 1
                        self.log(f"\n  Retry (attempt {attempt}) — {fn}")
                        hint = f"Upload failed. Previous search string: {current_ss}"
                        extra = failure_hints.get(fp, "")
                        if extra:
                            hint = hint + "\n\n" + extra
                        self._mrn_request_q.put((fn, fp, hint, current_ss, "Retry Failed Upload"))
                        response = self._mrn_response_q.get()

                        if response == "__STOP__":
                            self.log("  — Retry stopped by user")
                            self.processing = False
                            still_failed.append((fp, fn, current_ss, dc))   # with the search last tried
                            still_failed.extend(failed_path_items[i + 1:])
                            self._dialog_polling_active = False
                            failed_path_items = still_failed
                            break

                        if response is None:
                            self.log(f"  — Skipped (marked as processed)")
                            self._mark_processed(fp)
                            user_skipped_path.append((fn, current_ss))
                            self._note_outcome(fp, "skipped", note="Retry: you chose Skip")
                            break

                        self._note_fix(fp, f"Retry: you typed '{response}'"
                                       + (" (same as before)" if response == current_ss else ""), response)
                        current_ss = response
                        self.log(f"  Retrying with: {current_ss}...")
                        if self.process_path_patient(fp, current_ss, wait, date_collected=dc):
                            self._mark_processed(fp)
                            self._save_replay(fp, current_ss, dc)
                            self.log(f"  ✓ Retry successful")
                            successful += 1
                            break
                        else:
                            failure_hints[fp] = getattr(self, "_last_failure_hint", "") or ""
                            self.log(f"  ✗ Still failed — prompting again...")
                            self._note_fix(fp, "Retry failed" + (f": {failure_hints[fp]}" if failure_hints[fp] else ""))
                            self._stop_if_browser_gone()   # Chrome closed: the loop ends; signed out: waits
                    else:
                        # Main Stop pressed mid-retry: keep this file in the failed list.
                        still_failed.append((fp, fn, current_ss, dc))
                        continue
                    # propagate __STOP__ break out of the outer for loop
                    if response == "__STOP__":
                        break

                self._dialog_polling_active = False
                failed_path_items = still_failed

            live()
            if files_timed:
                self._learn_secs("Pathology", total_elapsed / files_timed, files_timed)
            # Stop the countdown thread and clear the display
            _eta_stop.set()
            self._eta_countdown_secs = 0
            self._eta_prefix = ""

            for item in failed_path_items:
                self._note_outcome(item[0], "failed")
            self._report_ocr_debug_after_run()
            self._timing_report()

            # Summary
            elapsed = time.time() - batch_start_time
            mins, secs = divmod(int(elapsed), 60)
            time_str = f"{mins}m {secs}s" if mins else f"{secs}s"

            self.log(f"\n{'='*60}")
            self.log(f"PATH PROCESSING COMPLETE")
            self.log(f"{'='*60}")
            self.log(f"Time taken:             {time_str}")
            self.log(f"Files in folder:        {total}")
            self.log(f"Already processed:      {len(already_done_files)} (skipped)")
            self.log(f"Successful:             {successful}"
                     + (f" ({auto_retried_ok} after an automatic retry)" if auto_retried_ok else ""))
            self.log(f"Failed:                 {len(failed_path_items)}")
            self.log(f"Skipped (no OCR/input): {len(skipped_path_files)}")
            self.log(f"Skipped by user:        {len(user_skipped_path)}")
            if left_out_path:
                self.log(f"Left out in Check Files: {len(left_out_path)} (offered again next run)")
            also = self.__dict__.get("_path_also_attached", {})
            for fp, other in also.items():
                self.log(f"⚠ {os.path.basename(fp)}: also in the chart found by '{other}' (an earlier "
                         f"attempt) — remove it there if that was the wrong patient")
                self._session_log(f"CHECK: {os.path.basename(fp)} also uploaded to the chart found by {other}")

            if already_done_files:
                self.log(f"\nAlready processed (skipped):")
                for fn in already_done_files:
                    self.log(f"  • {fn}")

            if skipped_path_files:
                self.log(f"\nSkipped (could not extract / no input):")
                for fn in skipped_path_files:
                    self.log(f"  • {fn}")

            if user_skipped_path:
                self.log(f"\nSkipped by user during retry:")
                for fn, ss in user_skipped_path:
                    self.log(f"  • {fn}  (search used: {ss})")

            if failed_path_items:
                self.log(f"\nFailed uploads (after retries):")
                for fp, fn, ss, dc in failed_path_items:
                    self.log(f"  • {fn}  (search: {ss})")

            self.log(f"{'='*60}")

            # Write failed/skipped lists to session log
            if skipped_path_files or user_skipped_path or failed_path_items:
                self._session_log("--- END OF RUN SUMMARY ---")
            for fn in skipped_path_files:
                self._session_log(f"SKIPPED (no input): {fn}")
            for fn, ss in user_skipped_path:
                self._session_log(f"SKIPPED (user, retry): {fn}  search={ss}")
            for fp, fn, ss, dc in failed_path_items:
                self._session_log(f"FAILED: {fn}  search={ss}")

            stopped = not self.processing
            rows = []
            for fp, fn, ss, dc in failed_path_items:
                rows.append(("Upload failed", fn, f"Search: {ss}", failure_hints.get(fp, ""), fp))
            for fn in skipped_path_files:
                rows.append(("No name / DOB", fn, "", "Could not read it; no search entered",
                             os.path.join(folder, fn)))
            for fn, ss in user_skipped_path:
                rows.append(("Skipped by you", fn, f"Search: {ss}", "Marked processed during retry",
                             os.path.join(folder, fn)))
            for fn in left_out_path:
                rows.append(("Left out", fn, "", "Left out in Check Files; offered again next run",
                             os.path.join(folder, fn)))
            for fp, other in also.items():
                rows.append(("Check chart", os.path.basename(fp), f"Search: {other}",
                             "An earlier attempt also put this report in that patient's chart — "
                             "remove it there if that patient was wrong", fp))
            failed_paths = {fp for fp, _fn, _ss, _dc in failed_path_items}
            skipped_names = {fn for fn, _ss in user_skipped_path}
            # Only reports that reached the chart: not failed, not skipped in a retry box.
            no_date_ok = [(fp, v) for fp, v in self._no_date_picks.items()
                          if fp not in failed_paths and os.path.basename(fp) not in skipped_names]
            for fp, (case_date, others, ss) in no_date_ok:
                rows.append(("Check case", os.path.basename(fp), f"Search: {ss}",
                             f"Collected date unreadable — attached to the {case_date} case"
                             + (f"; {others} other case(s) were possible" if others else ""), fp))
            counts = [("Successful", successful),
                      ("Worked on the automatic retry", auto_retried_ok),
                      ("Case picked without a date (check)", len(no_date_ok)),
                      ("Failed", len(failed_path_items)),
                      ("No name / DOB", len(skipped_path_files)),
                      ("Skipped by you", len(user_skipped_path)),
                      ("Left out in Check Files", len(left_out_path)),
                      ("Also in another chart (check)", len(also)),
                      ("Already processed earlier", len(already_done_files)),
                      ("Not reached (stopped)", total - reached)]
            note = "Test mode: only one file was processed (the first not uploaded yet)." if test_run else ""
            self._log_banner(f"END OF RUN {run}  ·  finished {time.strftime('%H:%M')}  ·  took {time_str}"
                             + ("  ·  stopped" if stopped else ""))
            self.log("")
            finished = True
            self._ui(self.progress_var.set, "Stopped" if stopped else "Complete")
            self._ui(self._show_run_results, "Pathology", time_str, counts, rows, stopped, note,
                     not_reached=total - reached, unit="file")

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

