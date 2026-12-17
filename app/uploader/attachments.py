"""Attachments: uploading a file, the attachment list, Specimen Results and Reviewed."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)


class AttachmentsMixin:

    # One browser call for all rows. Asking Selenium for each row's text is one
    # round trip per row: on a chart with ~20 attachments a live run spent 0.8-1.2 s
    # per read of the list, and the list is read about 8 times per patient.
    # Only shown elements count, and an element that isn't shown reads as "",
    # as with Selenium's .text.
    _VISIBLE_TEXTS_JS = """
        var how = arguments[0], sel = arguments[1], els = [];
        if (how === 'xpath') {
            var r = document.evaluate(sel, document, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
            for (var i = 0; i < r.snapshotLength; i++) els.push(r.snapshotItem(i));
        } else {
            els = Array.prototype.slice.call(document.querySelectorAll(sel));
        }
        return els.map(function (e) {
            if (!e.getClientRects().length) return '';
            var st = window.getComputedStyle(e);
            if (st.visibility === 'hidden' || st.display === 'none') return '';
            return e.innerText || '';
        });
    """

    def _visible_texts(self, how, selector):
        """Text of every matching element in one call ('' for one not shown), or
        None when the page can't be asked that way (then read element by element)."""
        try:
            got = self.driver.execute_script(self._VISIBLE_TEXTS_JS, how, selector)
        except Exception:
            return None
        if not isinstance(got, list) or not all(isinstance(t, str) for t in got):
            return None
        return got

    def _attachment_rows_text(self, settle=0.4, timeout=2.0):
        """Text of each row in the case's attachment list, once the list stops
        changing (or after `timeout`). [] if the list can't be read."""
        xpath = "//td[contains(@class,'file-type')]/ancestor::tr[1]"
        deadline = time.time() + timeout
        last, since, rows = -1, time.time(), []
        while True:
            texts = self._visible_texts("xpath", xpath)
            try:
                if texts is None:
                    texts = [el.text or "" for el in self.driver.find_elements(By.XPATH, xpath)]
                rows = [re.sub(r"\s+", " ", t).strip() for t in texts]
            except StaleElementReferenceException:
                rows = []
            except Exception:
                return []
            if len(rows) != last:
                last, since = len(rows), time.time()
            # An empty list may still be loading: it must stay empty for 1 s.
            elif time.time() - since >= (settle if rows else max(settle, 1.0)) or time.time() >= deadline:
                return rows
            if time.time() >= deadline:
                return rows
            time.sleep(0.1)

    @staticmethod
    def _row_names_file(row_text, file_path):
        """True when an attachment row shows this scan's file name (e.g. 12092026_002)."""
        stem = os.path.splitext(os.path.basename(file_path))[0]
        if len(stem) < 6:
            return False
        return re.search(r"(?<![\w])" + re.escape(stem) + r"(?![\w])", row_text or "",
                         re.IGNORECASE) is not None

    def _visible_attachment_types(self):
        css = "td.attached-value.file-type span.ng-binding.ng-isolate-scope"
        texts = self._visible_texts("css", css)
        if texts is not None:
            return {t.strip() for t in texts if t.strip()}
        found = set()
        try:
            spans = self.driver.find_elements(
                By.CSS_SELECTOR,
                "td.attached-value.file-type span.ng-binding.ng-isolate-scope",
            )
            for span in spans:
                try:
                    if span.is_displayed() and span.text.strip():
                        found.add(span.text.strip())
                except StaleElementReferenceException:
                    continue
        except Exception:
            pass
        return found

    def _wait_attachment_type(self, attachment_type, timeout=8):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if attachment_type in self._visible_attachment_types():
                return True
            time.sleep(0.15)
        return False

    def _type_box_shows(self, attachment_type, timeout):
        """True once the open Add Attachment dialog's Type box reads attachment_type."""
        want = attachment_type.strip().lower()
        deadline = time.time() + timeout
        while True:
            try:
                for el in self.driver.find_elements(
                        By.CSS_SELECTOR, ".modal.in [data-test-id='ss_dropdown_div_']"):
                    if want in (el.text or "").strip().lower():
                        return True
            except StaleElementReferenceException:
                pass
            except Exception:
                return False
            if time.time() >= deadline:
                return False
            time.sleep(0.05)

    def _scroll_specimen_lists(self):
        """Scroll every tall inner panel to the bottom, where new reports appear."""
        try:
            self.driver.execute_script(
                """
                var nodes = document.querySelectorAll('div, section');
                for (var i = 0; i < nodes.length; i++) {
                    var n = nodes[i];
                    if (n.scrollHeight > n.clientHeight + 40 && n.clientHeight > 120) {
                        var r = n.getBoundingClientRect();
                        if (r.width > 240 && r.left > 80) n.scrollTop = n.scrollHeight;
                    }
                }
                """
            )
        except Exception:
            pass

    def _specimen_list_names_file(self, file_path):
        """True when the open Specimen Results list shows this report's file name."""
        self._scroll_specimen_lists()
        stem = os.path.splitext(os.path.basename(file_path))[0]
        if len(stem) < 6:
            return False
        try:
            text = self.driver.execute_script(
                "var b = document.getElementById('sr_add_attachment_btn');"
                "var box = b && (b.closest('.panel, .modal-content, section') || b.parentElement);"
                "while (box && box.innerText.length < 200 && box.parentElement) box = box.parentElement;"
                "return box ? box.innerText : '';") or ""
        except Exception:
            return False
        return self._row_names_file(text, file_path)

    _REVIEWED_SEL = "button[ng-click='specResCtrl.onReviewed(attachment,true)']"

    def _reviewed_buttons(self):
        """The Reviewed buttons shown on the page (a hidden template or collapsed
        row's button is not one)."""
        shown = []
        for btn in self.driver.find_elements(By.CSS_SELECTOR, self._REVIEWED_SEL):
            try:
                if btn.is_displayed():
                    shown.append(btn)
            except StaleElementReferenceException:
                continue
        return shown

    def _reviewed_button_count(self):
        try:
            return len(self._reviewed_buttons())
        except Exception:
            return 0

    def _click_reviewed_for_file(self, file_path, allow_last_guess=True, need_name=False, _again=False):
        """Scroll the specimen list and click Reviewed on the report just uploaded.

        allow_last_guess=False (retry without a new upload): only click a button
        whose row names this file, or the only button on the page.
        need_name=True (no new button appeared after Done, and an older report has
        one): only a button whose row names this file; the only button on the page
        is the older report's.
        On failure self._reviewed_miss is "none" (no button at all) or
        "ambiguous" (buttons exist, none clearly belongs to this file)."""
        self._reviewed_miss = None
        # The new row is under the bottle list. Scroll every tall inner panel
        # to the bottom so those Reviewed buttons exist in view.
        self._scroll_specimen_lists()
        time.sleep(0.15)
        buttons = []
        for _try in range(3):
            buttons = self._reviewed_buttons()
            if buttons:
                break
            time.sleep(0.8)
        if not buttons:
            self.log("    ✗ No Reviewed button after scrolling — upload failed")
            self._reviewed_miss = "none"
            return False
        matched = []
        for btn in buttons:
            try:
                holder_text = self.driver.execute_script(
                    """
                    var el = arguments[0].closest('tr, li, .attachment-row, .row') || arguments[0].parentElement;
                    return el ? (el.innerText || '') : '';
                    """,
                    btn,
                ) or ""
            except Exception:
                holder_text = ""
            # Whole name only: a report "…_1" must not match the row of "…_10".
            if self._row_names_file(holder_text, file_path):
                matched.append(btn)
        if len(matched) == 1:
            target = matched[0]
            self.log("    Step 7: Reviewed button is on the row for this file")
        elif matched:
            # The same report attached more than once: the newest of its rows.
            target = matched[-1]
            self.log(f"    Step 7: {len(matched)} rows name this file — using the last one")
        elif need_name:
            self.log(f"    ✗ No new Reviewed button appeared and none of the {len(buttons)} "
                     f"names this file — not guessing (it would be an older report)")
            self._reviewed_miss = "ambiguous"
            return False
        elif len(buttons) == 1:
            target = buttons[0]
            self.log("    Step 7: Only one Reviewed button — using it")
        elif not allow_last_guess:
            self.log(
                f"    ✗ {len(buttons)} Reviewed buttons and none names this file — not guessing"
            )
            self._reviewed_miss = "ambiguous"
            return False
        else:
            target = buttons[-1]
            self.log(
                f"    Step 7: {len(buttons)} Reviewed buttons, filename not on a row — "
                "using the last one (the new upload)"
            )
        try:
            self._scroll_into_panel(target)
            time.sleep(0.1)
            self.driver.execute_script(
                "angular.element(arguments[0]).triggerHandler('click');", target
            )
        except StaleElementReferenceException:
            # The list was redrawn under the click: look again, once.
            if _again:
                self.log("    ✗ The report list kept changing — Reviewed not clicked")
                self._reviewed_miss = "ambiguous"
                return False
            self.log("    Step 7: the report list was redrawn — looking again")
            time.sleep(0.5)
            return self._click_reviewed_for_file(file_path, allow_last_guess, need_name, _again=True)
        time.sleep(0.5)   # kept: lets SIS save Reviewed before the next search
        return True

    def _rows_of_type(self, attachment_type):
        """The attachment list's rows of this type, read once ([] if none or unreadable)."""
        return [r for r in self._attachment_rows_text(settle=0, timeout=0)
                if attachment_type.lower() in r.lower()]

    def _confirm_upload(self, file_path, attachment_type, before, timeout=8):
        """After Done: True once a row names this file, or there is one more row of
        this type than before. False when the earlier rows of this type are read
        back and nothing new came (a return visit: the old row must not count as
        this upload). None when it can't be told (the old check decides)."""
        deadline = time.time() + timeout
        while True:
            now = self._rows_of_type(attachment_type)
            if any(self._row_names_file(r, file_path) for r in now) or len(now) > len(before):
                return True
            if time.time() >= deadline or not before:
                break
            time.sleep(0.2)
        return False if (before and now) else None

    def upload_single_attachment(self, file_path, attachment_type, wait, before=None):
        """Upload a single attachment with specified type. before: this type's rows
        from a settled read of the list (one quick read here when not given).
        After a failure, self._unconfirmed_upload is (file_path, type, rows before)
        when Done was clicked but the new row wasn't seen: it may have landed."""
        self._unconfirmed_upload = None
        try:
            # The list as it is now: an earlier attachment of the same type (a return
            # visit) must not count as this upload.
            if before is None:
                before = self._rows_of_type(attachment_type)

            # Step: Click "Add Attachment" button
            self.log(f"      → Clicking 'Add Attachment'...")
            add_attachment_btn = wait.until(EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Add Attachment')]")))
            add_attachment_btn.click()

            # Step: Click "Select Type" button. The wait below already holds until the
            # dialog's Type box is clickable; the short pause only lets the open
            # animation finish (this used to be a fixed 2 s).
            self.log(f"      → Clicking 'Select Type'...")
            select_type_btn = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, ".modal.in [data-test-id='ss_dropdown_div_']")))
            time.sleep(0.15)
            self.driver.execute_script("arguments[0].click();", select_type_btn)

            # Step: Click the specific attachment type button.
            # Scope to .modal.in so we never accidentally hit the background filter dropdown.
            # Use Angular's own triggerHandler('click') — the most reliable way to fire
            # ng-click in AngularJS; plain DOM clicks and ActionChains are often swallowed.
            self.log(f"      → Selecting type '{attachment_type}'...")
            type_xpath = (f"//div[contains(@class,'modal') and contains(@class,'in')]"
                          f"//div[@data-test-id='{attachment_type}']")
            # Wait until the option is actually showing (this used to be a fixed 1.5 s).
            try:
                WebDriverWait(self.driver, 5, poll_frequency=0.1).until(
                    EC.visibility_of_element_located((By.XPATH, type_xpath)))
            except TimeoutException:
                self.log(f"      → (type list not visible after 5s — trying anyway)")
            type_btn = wait.until(EC.presence_of_element_located((By.XPATH, type_xpath)))
            self.driver.execute_script("arguments[0].scrollIntoView(true);", type_btn)
            self.driver.execute_script("angular.element(arguments[0]).triggerHandler('click');", type_btn)
            # Wait until the dialog's Type box shows the chosen type (this used to be
            # fixed 0.3 s + 0.5 s pauses). If it never does, carry on as before.
            if not self._type_box_shows(attachment_type, 1.0):
                if not getattr(self, "_type_box_note_logged", False):
                    self._type_box_note_logged = True
                    self.log(f"      → (Type box did not show '{attachment_type}' — continuing)")

            # Step: Upload the file
            self.log(f"      → Uploading file...")
            file_input = wait.until(EC.presence_of_element_located((By.ID, "uploadBtn")))
            file_input.send_keys(file_path)

            # Wait for the Done button to become clickable — SIS enables it only
            # after the file has been accepted, making it a reliable upload-complete signal.
            self.log(f"      → Waiting for upload to complete...")
            done_btn = wait.until(EC.element_to_be_clickable((By.ID, "add_attachment_save")))
            self.log(f"      → File accepted, Done button is active")

            # Step: Click "Done" button
            self.log(f"      → Clicking 'Done'...")
            done_btn.click()

            # Wait for the modal to fully close before starting the next upload.
            # Without this, the next "Add Attachment" click can land on a still-open modal.
            try:
                wait.until(EC.invisibility_of_element_located((By.CSS_SELECTOR, ".modal.in")))
            except TimeoutException:
                self.log(f"      → (modal close timeout, waiting 2s extra)")
                time.sleep(2)

            self._unconfirmed_upload = (file_path, attachment_type, len(before))
            confirmed = self._confirm_upload(file_path, attachment_type, before)
            if confirmed is False:
                raise Exception(
                    f"{os.path.basename(file_path)} did not appear in the attachment list "
                    f"(still {len(before)} {attachment_type} row(s), as before the upload)")
            if confirmed is None and not self._wait_attachment_type(attachment_type):
                seen = self._visible_attachment_types()
                if seen:
                    raise Exception(
                        f"'{attachment_type}' did not appear in the attachment list. "
                        f"List shows: {', '.join(sorted(seen))}"
                    )
                self.log(f"      ⚠ Could not re-read the attachment list to confirm {attachment_type}")

            self._unconfirmed_upload = None
            self.log(f"      ✓ Successfully uploaded {attachment_type}")

        except Exception as e:
            self.log(f"      ✗ Failed to upload {attachment_type}: {short_error(e)}")
            raise

    def _dismiss_attachment_modal(self):
        """Click Cancel on the Add Attachment modal if it is still open.
        This ensures the search box is never hidden when moving to the next patient."""
        for attempt in range(3):
            try:
                # Instant check when nothing is showing (the normal case after an
                # upload, whose Done step already waited for the dialog to close).
                if not any(el.is_displayed()
                           for el in self.driver.find_elements(By.ID, "add_attachment_cancel")):
                    return
                cancel_btn = WebDriverWait(self.driver, 0.5, poll_frequency=0.1).until(
                    EC.element_to_be_clickable((By.ID, "add_attachment_cancel"))
                )
                cancel_btn.click()
                self.log(f"    → Add Attachment panel dismissed (Cancel clicked)")
                return
            except TimeoutException:
                return  # Modal already closed — nothing to do
            except StaleElementReferenceException:
                # Angular re-rendered between find and click — re-find and retry
                time.sleep(0.5)
                continue
