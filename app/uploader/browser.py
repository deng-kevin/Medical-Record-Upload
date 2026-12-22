"""Chrome and the SIS page: opening Chrome, pop-ups and WalkMe, patient search and selection."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)


class BrowserMixin:

    @staticmethod
    def _profile_in_use():
        """True while a Chrome window is open on this program's Chrome profile.
        A running Chrome holds the profile's lockfile open, so it can't be opened
        here; a lockfile left behind by a crash can, and doesn't count."""
        lock = os.path.join(CHROME_PROFILE_DIR, "lockfile")
        if not os.path.exists(lock):
            return False
        try:
            open(lock, "ab").close()
            return False
        except OSError:
            return True

    def _browser_alive(self):
        """True when the Chrome this program opened is still open."""
        if not self.driver:
            return False
        # chromedriver gone: asking it would take ~16 s of connection retries
        # (measured), with the window frozen. Its process says so at once.
        process = getattr(getattr(self.driver, "service", None), "process", None)
        if process is not None and process.poll() is not None:
            return False
        try:
            return bool(self.driver.window_handles)
        except Exception:
            return False

    def _signed_out(self):
        """True when Chrome shows a sign-in page instead of SIS: a password box
        showing, and no SIS patient search box (so a password field inside SIS
        itself never counts)."""
        try:
            shown = lambda sel: any(e.is_displayed() for e in
                                    self.driver.find_elements(By.CSS_SELECTOR, sel))
            return shown("input[type='password']") and not shown("input[role='searchbox']")
        except Exception:
            return False

    def _stop_if_browser_gone(self):
        """After a failed upload: when Chrome was closed (or chromedriver
        stopped), stop the run instead of failing every patient left, retrying
        them all and then asking about each one. True when the run was stopped.
        When SIS signed the user out, the run waits for them to sign in again."""
        if self._browser_alive():
            if self.processing and self._signed_out():
                return not self._wait_for_sign_in()
            return False
        if self.processing:
            self.processing = False
            self._stop_reason = "Run stopped: Chrome was closed."
            self.log("⚠ Chrome was closed (or stopped answering), so the run stopped here. "
                     "Nothing not yet done was marked done: click Open Browser, sign in, "
                     "then Start Processing to go on.")
        return True

    def _wait_for_sign_in(self, what="run"):
        """SIS signed the user out mid-run (session timeout). Ask them to sign
        in again and wait; the failed patient gets its automatic retry later.
        False (run stopped) if they click Cancel. what: "run" or "Check Files"."""
        the = "the run" if what == "run" else what
        self.log(f"⚠ SIS signed you out. {the[0].upper() + the[1:]} is waiting: sign in again "
                 f"in Chrome, then click OK.")
        self._ui(self._set_title_progress, "Sign in to SIS")
        while True:
            go_on = self._ui_wait(
                messagebox.askokcancel, "Signed out of SIS",
                f"SIS signed you out, so {the} is waiting.\n\n"
                "Sign in again in Chrome (and switch to Nursing Mode), then click OK to go on.\n"
                + ("Cancel stops the run." if what == "run" else
                   "Cancel stops looking patients up in SIS (the run checks them as it goes)."))
            if not go_on:
                if what == "run":
                    self.processing = False
                    self._stop_reason = "Run stopped: signed out of SIS."
                return False
            if not self._browser_alive():
                if what == "run":
                    self._stop_if_browser_gone()  # Chrome was closed meanwhile: stop
                return False
            if not self._signed_out():
                self.log(f"Signed in again: {the} goes on.")
                return True
            self.log("Still on the sign-in page.")

    def open_browser(self):
        """Open Chrome on SIS. Chrome starts in the background, so the window
        keeps responding while it does."""
        if getattr(self, "_browser_opening", False):
            self.log("Chrome is already starting…")
            return
        if self.driver:
            if self._browser_alive():
                self.log("Chrome is already open.")
                return
            try:
                self.driver.quit()          # the window was closed: start a new one
            except Exception:
                pass
            self.driver = None
        url = self._full_url(self.url_entry.get())
        if not url:
            self.log("⚠ No SIS Complete URL. Enter it under ⚙ Settings, then click Open Browser.")
            messagebox.showwarning("SIS Complete URL", "Enter the SIS Complete URL under ⚙ Settings first.")
            return
        if self._profile_in_use():
            self.log("⚠ A Chrome window using this program's profile is already open. Close it: "
                     "the browser opens by itself once it is closed.")
            self._watch_profile()
            return
        self.log("Opening Chrome browser...")
        self._browser_opening = True
        self._browser_thread = threading.Thread(target=self._open_browser_worker, args=(url,), daemon=True)
        self._browser_thread.start()

    @staticmethod
    def _full_url(text):
        """The SIS address with its https:// (Chrome refuses an address without one,
        after its window has already opened)."""
        url = (text or "").strip()
        if url and not re.match(r"(?i)^([a-z][a-z0-9+.\-]*://|about:|data:|file:)", url):
            url = "https://" + url.lstrip("/")
        return url

    def _open_browser_worker(self, url):
        try:
            options = webdriver.ChromeOptions()
            options.add_experimental_option("detach", True)
            options.add_experimental_option("excludeSwitches", ["enable-automation"])
            options.add_experimental_option("useAutomationExtension", False)
            options.add_argument("--start-maximized")
            options.add_argument("--disable-blink-features=AutomationControlled")
            options.add_argument(f"--user-data-dir={CHROME_PROFILE_DIR}")
            options.add_argument("--profile-directory=Default")
            # Keep SIS running at full speed when this Chrome window is minimized
            # or behind other windows. Without these, Chrome slows a background
            # page's timers and drawing, and search results showed up too late.
            options.add_argument("--disable-background-timer-throttling")
            options.add_argument("--disable-backgrounding-occluded-windows")
            options.add_argument("--disable-renderer-backgrounding")
            driver = webdriver.Chrome(options=options)
            self.driver = driver
            driver.get(url)
            self.log("Please log in to SIS Complete, Switch to Nursing Mode")
            # Give time to sign in before pointing at the next step.
            self._ui(self.root.after, 5000,
                     lambda: self.log("Click 'Start Processing' to begin (it runs Check Files first if needed)"))
        except Exception as e:
            why = error_detail(e, "Chrome didn't answer in time")
            self.log(f"ERROR: Failed to open browser: {why}")
            self._ui(messagebox.showerror, "Error", f"Failed to open browser:\n{short_error(e)}")
        finally:
            self._browser_opening = False

    def _watch_profile(self):
        """While another Chrome has the profile, look every 2 s; once it is
        closed, open the browser (the startup message promises this)."""
        if getattr(self, "_profile_watch_on", False):
            return
        self._profile_watch_on = True
        def look():
            if self.driver or not self._profile_in_use():
                self._profile_watch_on = False
                if not self.driver:
                    self.log("That Chrome window was closed: opening the browser now.")
                    self.open_browser()
                return
            self.root.after(2000, look)
        self.root.after(2000, look)

    def _open_pdf_in_chrome(self, file_path):
        """Open a PDF in Chrome using the same user-data-dir as the Selenium session."""
        chrome_candidates = [
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ]
        chrome_exe = next((p for p in chrome_candidates if os.path.exists(p)), None)
        if not chrome_exe:
            messagebox.showerror("Open File", "Could not locate Chrome. Is it installed?")
            return
        try:
            subprocess.Popen(
                [
                    chrome_exe,
                    f"--user-data-dir={CHROME_PROFILE_DIR}",
                    "--profile-directory=Default",
                    file_path,
                ],
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception as e:
            messagebox.showerror("Open File", f"Could not open file:\n{e}")

    _WALKME_JS = r"""
        var shown = function (e) {
            if (!e) return false;
            var st = window.getComputedStyle(e);
            return st.display !== 'none' && st.visibility !== 'hidden' && e.getClientRects().length > 0;
        };
        var overlay = document.getElementById('walkme-overlay-all');
        var popups = Array.prototype.filter.call(document.querySelectorAll(
            '[id^="walkme-popup"], [id^="walkme-balloon"], [class*="walkme-custom-balloon"], '
            + '[class*="walkme-popup"]'), shown);
        if (!shown(overlay) && !popups.length) return '';
        var closers = document.querySelectorAll(
            '[class*="walkme"][class*="close"], [class*="walkme-x-button"], '
            + '[class*="walkme"] [class*="close"], .wm-close-button, [class*="walkme"] [aria-label="Close"]');
        for (var i = 0; i < closers.length; i++) {
            if (shown(closers[i])) { closers[i].click(); return 'closed'; }
        }
        if (overlay) overlay.style.display = 'none';
        popups.forEach(function (p) { p.style.display = 'none'; });
        return 'hidden';
    """

    def _close_walkme(self):
        """SIS shows WalkMe announcements over a dimmed full-screen layer
        (#walkme-overlay-all) that swallows every click. Close it with its own X,
        or hide the layer when it has none. Returns what was done, or ''."""
        try:
            done = self.driver.execute_script(self._WALKME_JS) or ""
            if done == "closed":
                time.sleep(0.4)
                again = self.driver.execute_script(self._WALKME_JS) or ""
                if again:
                    done = "closed and hidden"
            return done
        except Exception:
            return ""

    # SIS's newer (PrimeNG) pop-ups: a .p-dialog over a dimmed .p-dialog-mask that
    # takes every click (seen: the search box "click intercepted" for every patient
    # after one chart, until the user closed it by hand). Closed with the dialog's
    # own X, never with one of its buttons (those could confirm something).
    _PRIME_JS = r"""
        var shown = function (e) {
            if (!e) return false;
            var st = window.getComputedStyle(e);
            return st.display !== 'none' && st.visibility !== 'hidden' && e.getClientRects().length > 0;
        };
        var out = [];
        var dialogs = Array.prototype.filter.call(document.querySelectorAll('.p-dialog'), shown);
        dialogs.forEach(function (d) {
            var t = d.querySelector('.p-dialog-title') || d.querySelector('.p-dialog-header');
            var title = ((t && t.innerText) || '').replace(/\s+/g, ' ').trim().slice(0, 60) || 'untitled';
            var x = d.querySelector('.p-dialog-header-close');
            if (shown(x)) { x.click(); out.push(title); }
            else out.push(title + ' (no X)');
        });
        if (!dialogs.length) {
            var masks = Array.prototype.filter.call(document.querySelectorAll('.p-dialog-mask'), shown);
            if (masks.length) out.push('dim layer');
        }
        return out;
    """

    def _close_prime_dialogs(self):
        """Close SIS PrimeNG pop-ups that cover the page: their X, then Escape for
        any still there. Returns their titles (for the log), or []."""
        try:
            found = self.driver.execute_script(self._PRIME_JS) or []
        except Exception:
            return []
        if not isinstance(found, list) or not found:
            return []
        time.sleep(0.4)
        try:
            if self.driver.execute_script(self._PRIME_JS):
                from selenium.webdriver.common.action_chains import ActionChains
                ActionChains(self.driver).send_keys(Keys.ESCAPE).perform()
                time.sleep(0.4)
                # A dim layer left with no pop-up in it has nothing to close it:
                # hide it (as WalkMe's), so it stops taking clicks.
                self.driver.execute_script("""
                    document.querySelectorAll('.p-dialog-mask').forEach(function (m) {
                        var d = m.querySelector('.p-dialog');
                        if (!d || d.getClientRects().length === 0) m.style.display = 'none';
                    });""")
        except Exception:
            pass
        return [str(t) for t in found]

    def _wait_chart(self, condition, timeout=15):
        """Wait for the opened chart (condition = an EC check). When it doesn't
        show, an SIS pop-up may be covering it: close that, then wait once more."""
        try:
            return WebDriverWait(self.driver, timeout).until(condition)
        except TimeoutException:
            shut = self._close_prime_dialogs()
            if not shut:
                raise
            self.log(f"    Closed an SIS window that covered the chart: {', '.join(shut)}")
            return WebDriverWait(self.driver, 8).until(condition)

    def _bring_chrome_forward(self):
        """Put the program's Chrome window in front: minimize it, then give it back
        its own state (normal or maximized). Windows lets a window that is
        restored come to the front, which focusing it from here would not."""
        try:
            w = self.driver.execute_cdp_cmd("Browser.getWindowForTarget", {})
            wid, state = w["windowId"], (w.get("bounds") or {}).get("windowState", "normal")
            if state == "minimized":
                state = "normal"
            self.driver.execute_cdp_cmd("Browser.setWindowBounds",
                                        {"windowId": wid, "bounds": {"windowState": "minimized"}})
            self.driver.execute_cdp_cmd("Browser.setWindowBounds",
                                        {"windowId": wid, "bounds": {"windowState": state}})
        except Exception:
            pass

    def _after_show_in_sis(self, then):
        """True when Show in SIS is still opening a chart: `then` runs again once it
        has finished, so two things never drive Chrome at once. Main thread."""
        if not self.__dict__.get("_showing_in_sis"):
            return False
        if not self.__dict__.get("_waiting_for_show"):
            self._waiting_for_show = True
            self.log("Waiting a moment: Show in SIS is still opening a chart…")
        def again():
            if self.__dict__.get("_showing_in_sis"):
                self.root.after(300, again)
            else:
                self._waiting_for_show = False
                then()
        self.root.after(300, again)
        return True

    def _show_in_sis(self, search, parent=None):
        """Open a patient's chart in the program's Chrome, for you to look at or fix
        by hand: the search and the click on its one result, nothing else (no
        upload, no case opened, nothing signed). Several patients match: the list
        is left open in Chrome to pick from. Main thread (a button)."""
        search = (search or "").strip()
        if not search:
            return
        if self.__dict__.get("_run_active") or self.__dict__.get("_checking"):
            messagebox.showinfo("Show in SIS", "Wait until the run or Check Files has finished.",
                                parent=parent)
            return
        if not self._browser_alive():
            messagebox.showinfo("Show in SIS", "Chrome isn't open. Click Open Browser, sign in, "
                                "then try again.", parent=parent)
            return
        if self.__dict__.get("_showing_in_sis"):
            return
        self._showing_in_sis = True
        def work():
            try:
                self.log(f"\nShow in SIS: {search}")
                wait = WebDriverWait(self.driver, 15)
                self._last_failure_hint = ""
                self._dismiss_blockers()
                box = self._click_search_box(wait)
                box.send_keys(Keys.CONTROL + 'a')
                box.send_keys(Keys.DELETE)
                box.send_keys(search)
                if self._click_search_result(wait, search):
                    self.log("  ✓ Chart opened in Chrome (nothing was changed)")
                else:
                    hint = self.__dict__.get("_last_failure_hint") or "SIS didn't show one patient for it."
                    self.log(f"  The search is left open in Chrome: {hint}")
                self._bring_chrome_forward()
            except Exception as e:
                self.log(f"  ⚠ Show in SIS didn't work: {short_error(e)}")
            finally:
                self._showing_in_sis = False
        threading.Thread(target=work, daemon=True).start()

    def _settle_case_panels(self, limit=0.5, steady=0.25):
        """Let Angular finish drawing a chart's case panels: done once their number
        holds steady for `steady` s, never longer than `limit` (the old fixed wait)."""
        t_end, last, since = time.time() + limit, -1, time.time()
        while time.time() < t_end:
            try:
                n = len(self.driver.find_elements(By.CSS_SELECTOR, ".panel-default.ng-isolate-scope"))
            except Exception:
                return
            if n != last:
                last, since = n, time.time()
            elif time.time() - since >= steady:
                return
            time.sleep(0.05)

    def _click_search_box(self, wait):
        """The search box, found and clicked. When a pop-up takes the click
        ("element click intercepted"), close it and click again."""
        box = self._find_search_box(wait)
        for attempt in range(3):
            try:
                box.click()
                return box
            except (ElementClickInterceptedException, StaleElementReferenceException) as e:
                if attempt == 2:
                    raise
                if isinstance(e, ElementClickInterceptedException):
                    # An SIS window left open (Add Attachment) first: closed for sure,
                    # or the page reloaded. Every patient after it failed otherwise.
                    note = self._clear_open_modal()
                    if note:
                        self.log(f"    The search box was covered: {note}")
                shut = self._close_prime_dialogs()
                if shut:
                    self.log(f"    Closed an SIS window that covered the search box: {', '.join(shut)}")
                elif isinstance(e, ElementClickInterceptedException):
                    self._dismiss_blockers()
                    time.sleep(0.5)
                box = self._find_search_box(wait)
        return box

    _OPEN_MODAL_JS = """
        var m = document.querySelector('.modal.in');
        if (!m || m.getClientRects().length === 0) return null;
        var t = m.querySelector('.modal-title, .modal-header h4, h4, h3');
        return {title: ((t && t.innerText) || 'SIS').trim().slice(0, 40),
                saving: /saving/i.test(m.innerText || '')};"""

    def _clear_open_modal(self, save_wait=20.0):
        """An SIS window (.modal.in) left open over the page. A save in it is let
        finish first (cancelling could lose the file); then the Add Attachment
        window's own Cancel (or its X). If it is still open, the page is reloaded:
        nothing in it is the program's to keep. Never clicks Sign, Yes or Override.
        Returns what was done, for the log, or '' when nothing was open."""
        def open_modal():
            try:
                return self.driver.execute_script(self._OPEN_MODAL_JS)
            except Exception:
                return None
        def gone_within(secs):
            end = time.time() + secs
            while time.time() < end:
                if not open_modal():
                    return True
                time.sleep(0.2)
            return not open_modal()
        found = open_modal()
        if not found:
            return ""
        title = found.get("title") or "SIS"
        if found.get("saving"):
            end = time.time() + save_wait
            while time.time() < end and (open_modal() or {}).get("saving"):
                time.sleep(0.5)
            if not open_modal():
                return f"waited for the '{title}' window to finish saving"
        for button in ("#add_attachment_cancel", "#add_attch_cancel_icon"):   # Cancel, then its X
            try:
                self.driver.execute_script("""
                    var m = document.querySelector('.modal.in');
                    var b = m && m.querySelector(arguments[0]);
                    if (!b) return;
                    try { angular.element(b).triggerHandler('click'); } catch (e) { b.click(); }""", button)
            except Exception:
                pass
            if gone_within(2.0):
                return f"closed the '{title}' window"
        try:
            self.driver.refresh()
        except Exception as e:
            return f"the '{title}' window would not close, and reloading the page failed ({short_error(e)})"
        if gone_within(15.0):
            return f"the '{title}' window would not close: reloaded the page"
        return f"the '{title}' window is still open after reloading the page"

    def _dismiss_blockers(self):
        """Close an error popup, a WalkMe announcement, or a leftover attachment
        dialog. Never signs or overrides."""
        if not self.driver:
            return
        closed = []
        walkme = self._close_walkme()
        if walkme:
            closed.append(f"SIS announcement (WalkMe, {walkme})")
        prime = self._close_prime_dialogs()
        if prime:
            closed.append("SIS window (" + ", ".join(prime) + ")")
        try:
            for ok in self.driver.find_elements(
                By.CSS_SELECTOR, "[ng-click='ErrorNotificationCtrl.okClicked()']"
            ):
                if ok.is_displayed():
                    self.driver.execute_script(
                        "angular.element(arguments[0]).triggerHandler('click');", ok
                    )
                    closed.append("error popup")
                    time.sleep(0.3)
                    break
        except Exception:
            pass
        try:
            for cancel in self.driver.find_elements(By.ID, "add_attachment_cancel"):
                if cancel.is_displayed():
                    self.driver.execute_script("arguments[0].click();", cancel)
                    closed.append("attachment window")
                    time.sleep(0.3)
                    break
        except Exception:
            pass
        if closed:
            self.log(f"    Cleared leftover UI: {', '.join(closed)}")

    def _describe_screen(self):
        parts = []
        try:
            for msg in self.driver.find_elements(
                By.CSS_SELECTOR, "[data-test-id='error_notification_message']"
            ):
                if msg.is_displayed() and msg.text.strip():
                    parts.append("SIS says: " + msg.text.strip()[:200])
                    break
        except Exception:
            pass
        try:
            if self.driver.find_elements(By.CSS_SELECTOR, ".modal.in, .p-dialog-mask"):
                parts.append("a dialog is still open")
            boxes = self.driver.find_elements(By.CSS_SELECTOR, "input[role='searchbox']")
            if boxes:
                parts.append("search box = '%s'" % ((boxes[0].get_attribute("value") or "")[:40]))
        except Exception:
            pass
        return "; ".join(parts) if parts else "page state could not be read"

    def _note_failure(self, step):
        desc = self._describe_screen()
        self.log(f"    Screen: {desc}")
        prior = getattr(self, "_last_failure_hint", "") or ""
        combined = f"Step {step}. {desc}"
        if prior and prior not in combined:
            combined = prior + "\n" + combined
        self._last_failure_hint = combined
        self._dismiss_blockers()
        try:
            self._dismiss_attachment_modal()
        except Exception:
            pass

    def _find_search_box(self, wait):
        # "Clickable" passes even under a WalkMe overlay, then the real click is
        # intercepted. Clear it first (one quick script call when nothing is there).
        if self._close_walkme():
            self.log("    Closed an SIS announcement (WalkMe) that covered the page")
        try:
            return wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "input[role='searchbox']")))
        except TimeoutException:
            self.log("    Search box was not ready — closing dialogs and trying once more")
            self._dismiss_blockers()
            try:
                self._dismiss_attachment_modal()
            except Exception:
                pass
            return wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "input[role='searchbox']")))

    def _visible_search_rows(self):
        rows = []
        for result in self.driver.find_elements(
                By.CSS_SELECTOR, "[data-test-id='patient-search-bar-result']"):
            try:
                if result.is_displayed():
                    rows.append(result)
            except StaleElementReferenceException:
                continue
        return rows

    def _wait_search_rows(self, timeout):
        """Visible search rows once the list has stopped changing, or [] after timeout."""
        deadline = time.time() + timeout
        visible, last_count, steady_since = [], -1, None
        while time.time() < deadline:
            visible = self._visible_search_rows()
            if visible:
                if len(visible) != last_count:
                    last_count, steady_since = len(visible), time.time()
                elif time.time() - steady_since >= 0.3:
                    break
            else:
                last_count, steady_since = -1, None
            time.sleep(0.1)
        return self._visible_search_rows() if visible else visible

    def _path_search_by_last_name(self, wait, search_string):
        """Fallback when 'Last, First MM/DD/YYYY' finds nobody (usually an OCR slip
        in the first name, e.g. 'Cyde' for 'Clyde'). Searches the last name only
        and clicks a row ONLY if its DOB matches exactly, its first name is a close
        spelling match, and it is the only such row. Returns True if clicked."""
        m = re.match(r"^\s*([^,]+?)\s*,\s*(.+?)\s+(\d{2}/\d{2}/\d{4})\s*$", search_string or "")
        if not m:
            return False          # a chart ID / MRN search — nothing to fall back to
        last, first, dob = m.group(1).strip(), m.group(2).strip(), m.group(3)
        if len(re.sub(r"[^A-Za-z]", "", last)) < 2:
            return False
        self.log(f"    Step 2: No patient for the full name — searching last name '{last}' "
                 f"and matching DOB {dob}...")
        queries = [last]
        initial = re.sub(r"[^A-Za-z]", "", first)[:1]
        if initial:
            # A common surname fills SIS's list (40 rows seen) before the right
            # patient shows; "Last, F" narrows it. Used only when the list is full.
            queries.append(f"{last}, {initial.upper()}")
        # SIS may list "De Jesus Carranza Preza" as "DE JESUS CARRANZA-PREZA": when the
        # whole last name shows nobody, its first words are searched. A row must still
        # have the whole last name (letters only), the DOB and a close first name.
        words = last.split()
        shorter = [" ".join(words[:k]) for k in range(len(words) - 1, 0, -1)]
        shorter = [q for q in shorter if len(re.sub(r"[^A-Za-z]", "", q)) >= 4]
        hits = []
        for qi, query in enumerate(queries):
            search_box = self._click_search_box(wait)
            search_box.send_keys(Keys.CONTROL + 'a')
            search_box.send_keys(Keys.DELETE)
            search_box.send_keys(query)
            rows = self._wait_search_rows(20)
            self.log(f"    Step 2: Search '{query}' showed {len(rows)} row(s)")
            self._log_results([self._row_text(r) for r in rows])
            hits = self._rows_matching_patient(rows, last, first, dob)
            if not hits and rows and len(rows) < 30:
                # The list can still be redrawing after typing (a short list from a
                # partly typed query). Read it once more before giving up.
                time.sleep(0.8)
                again = self._wait_search_rows(3)
                hits = self._rows_matching_patient(again, last, first, dob)
                if len(again) != len(rows):
                    self.log(f"    Step 2: List changed to {len(again)} row(s) on a second look")
                rows = again or rows
                if not hits:
                    self.log("    Step 2: Rows seen: " + " | ".join(
                        self._row_text(r)[:60] for r in rows[:5]))
            if hits or qi + 1 >= len(queries) or len(rows) < 30:
                break
            self.log(f"    Step 2: List looks full — narrowing with the first initial...")
        for query in shorter if not hits and not rows else []:
            search_box = self._click_search_box(wait)
            search_box.send_keys(Keys.CONTROL + 'a')
            search_box.send_keys(Keys.DELETE)
            search_box.send_keys(query)
            rows = self._wait_search_rows(6)
            self.log(f"    Step 2: Search '{query}' (the last name's first words) showed {len(rows)} row(s)")
            hits = self._rows_matching_patient(rows, last, first, dob)
            if not hits and rows:
                time.sleep(0.8)          # the list can still be redrawing: once more
                hits = self._rows_matching_patient(self._wait_search_rows(3), last, first, dob)
            if hits:
                break
        if len(hits) == 1:
            self.log(f"    ✓ Found one row with last name '{last}', DOB {dob} and a close "
                     f"first-name match ({hits[0][1]:.0%}) — selecting it")
            self._fallback_row_text = self._row_text(hits[0][0])
            self.driver.execute_script("arguments[0].click();", hits[0][0])
            return True
        if hits:
            self.log(f"    ✗ {len(hits)} rows match last name + DOB — not guessing")
        else:
            self.log(f"    ✗ No row with last name '{last}', DOB {dob} and a similar first name")
        return False

    @staticmethod
    def _row_text(row):
        try:
            return re.sub(r"\s+", " ", row.text or "").strip()
        except Exception:
            return ""

    def _rows_matching_patient(self, rows, last, first, dob):
        """Rows whose last name equals `last`, DOB equals `dob`, and first name is a
        close spelling match for `first`. Returns [(row, similarity)]."""
        import difflib
        norm = lambda t: re.sub(r"[^a-z]", "", t.lower())
        hits = []
        for row in rows:
            try:
                text = re.sub(r"\s+", " ", row.text or "").strip()
            except StaleElementReferenceException:
                continue
            if dob not in text:
                continue
            rm = re.match(r"^\s*([^,]+?)\s*,\s*([^\d]+?)\s+\d", text)
            if not rm or norm(rm.group(1)) != norm(last):
                continue
            row_first, ocr_first = norm(rm.group(2)), norm(first)
            ratio = difflib.SequenceMatcher(None, ocr_first, row_first).ratio()
            if ratio >= 0.75 or (ocr_first and ocr_first in row_first):
                hits.append((row, ratio))
        return hits

    def _log_results(self, texts, most=8):
        """One 'Result:' line per row the search returned (at most `most`)."""
        self.log(f"    Search returned {len(texts)} row(s)")
        for text in texts[:most]:
            self.log(f"    Result: {text}")
        if len(texts) > most:
            self.log(f"    … and {len(texts) - most} more")

    @staticmethod
    def _row_fits(row_text, must_contain):
        """Loose check for a lone row of a name + DOB search (Pathology): it shows
        the DOB or the last name, as SIS rows do ("LAST, FIRST … MM/DD/YYYY").
        Anything else is plainly another patient, or the previous patient's list
        not yet redrawn. ID searches pass: what SIS shows of an ID in a row isn't
        known, and Records checks the chart's MRN after opening it."""
        text = re.sub(r"\s+", " ", row_text or "").lower()
        want = re.sub(r"\s+", " ", must_contain or "").strip().lower()
        if not want:
            return True
        dob = re.search(r"\d{1,2}/\d{1,2}/\d{4}", want)
        if dob:
            if dob.group(0) in text:
                return True
            last = want.split(",")[0].strip()
            return len(last) >= 2 and last in text
        return True

    @staticmethod
    def _row_is_patient(row_text, must_contain):
        """When a search shows several rows: does this one belong to the patient
        searched? Rows read "LAST, FIRST MRN SEX, MM/DD/YYYY (AGE yrs)".
        Name + DOB search: the same DOB, the same last name and a close spelling of
        the first name (a twin or anyone else born that day is not a match).
        ID search: the ID as a whole number or word in the row, never part of a
        longer number or digits running across the MRN and the DOB."""
        import difflib
        text = re.sub(r"\s+", " ", row_text or "").strip()
        low = text.lower()
        needle = re.sub(r"\s+", " ", must_contain or "").strip().lower()
        if not needle:
            return False
        norm = lambda t: re.sub(r"[^a-z]", "", t.lower())
        dates = lambda t: {(int(m), int(d), int(y)) for m, d, y in
                           re.findall(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", t)}
        want = dates(needle)
        if want:
            sm = re.match(r"^\s*([^,]+?)\s*,\s*([^\d]*?)\s*\d", needle)
            rm = re.match(r"^\s*([^,]+?)\s*,\s*([^\d]+?)\s+\d", text)
            if not sm or not rm or not (want & dates(text)):
                return False
            if norm(rm.group(1)) != norm(sm.group(1)) or not norm(sm.group(1)):
                return False
            first, row_first = norm(sm.group(2)), norm(rm.group(2))
            if not first:
                return True                      # last name + DOB only were searched
            return (first in row_first or row_first.startswith(first)
                    or difflib.SequenceMatcher(None, first, row_first).ratio() >= 0.75)
        if re.search(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])", low):
            return True
        digits = re.sub(r"\D", "", needle)
        if len(digits) >= 4:
            return digits in re.findall(r"\d+", text)
        parts = [part for part in re.split(r"[\s,]+", needle) if len(part) > 2]
        return bool(parts) and all(part in low for part in parts)

    def _records_mrn_by_name(self, last, first, dob):
        """The MRN of the one SIS patient named `last`, `first` (close spelling) and
        born `dob` (exactly), read from its search row; None otherwise. Clicks
        nothing: the chart is opened later by that MRN, as usual."""
        wait = WebDriverWait(self.driver, 15)
        for query in (f"{last}, {first} {dob}", last):
            box = self._click_search_box(wait)
            box.send_keys(Keys.CONTROL + 'a')
            box.send_keys(Keys.DELETE)
            box.send_keys(query)
            rows = self._wait_search_rows(10)
            hits = self._rows_matching_patient(rows, last, first, dob)
            if len(hits) > 1:
                self.log(f"    {len(hits)} patients in SIS with that name and DOB — not guessing")
                return None
            if len(hits) == 1:
                m = re.search(r",\s*[^\d]+?\s+(\d{4,7})\b", self._row_text(hits[0][0]))
                return m.group(1) if m else None
        return None

    def _facesheet_dob(self, demo_file, mrn):
        """Records: the facesheet's DOB, while the MRN used is still the one read from
        that facesheet (a typed or corrected MRN isn't checked against it)."""
        got = self.__dict__.get("dob_cache", {}).get(demo_file)
        return got[1] if got and got[0] == mrn else None

    def _dob_conflict(self, row_text, dob, mrn):
        """True (and logged) when the row SIS shows for this MRN has a birth date and
        it isn't the facesheet's: the MRN was probably misread as another patient's."""
        self._last_dob_conflict = None
        if not dob:
            return False
        def ymd(s):
            m = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})", s or "")
            return (int(m.group(3)), int(m.group(1)), int(m.group(2))) if m else None
        want = ymd(dob)
        shown = [d for d in re.findall(r"\b\d{1,2}/\d{1,2}/\d{4}\b", row_text or "") if ymd(d)]
        if not want or not shown or any(ymd(d) == want for d in shown):
            return False
        self._last_dob_conflict = (shown[0], dob)
        self._last_failure_hint = (
            f"SIS's patient with MRN {mrn} was born {shown[0]}, but the facesheet says {dob}. "
            f"The MRN may be misread: check it on the scan and type the right one.")
        self.log(f"    ✗ MRN {mrn} in SIS is a patient born {shown[0]}; the facesheet says {dob} — "
                 "not opening that chart (MRN misread?)")
        return True

    def _click_search_result(self, wait, must_contain, dob=None):
        """Click the patient row that matches. One row is clicked. Several rows require a unique match.
        dob (Records): the facesheet's DOB; a row with another birth date isn't opened."""
        self._last_dob_conflict = None
        # Wait for VISIBLE result rows, and for the list to stop changing. Hidden
        # rows left from an earlier search used to end this wait at once, so the
        # check ran before the new results drew and failed ("no visible patient").
        # SIS name searches have taken over 9 s on a busy day; results are used
        # the moment they appear, so a longer limit only matters when nobody matches.
        visible = self._wait_search_rows(20)
        if not visible:
            self._last_failure_hint = "The search dropdown opened but had no visible patient."
            self.log("    ✗ Search dropdown opened but no visible patient row")
            return False
        texts = []
        for result in visible:
            try:
                texts.append(re.sub(r"\s+", " ", result.text or "").strip())
            except StaleElementReferenceException:
                texts.append("")
        self._log_results(texts)
        if len(visible) == 1:
            if not self._row_fits(texts[0], must_contain):
                # Maybe the list from the last patient, still being redrawn: one more look.
                time.sleep(1.0)
                again = self._wait_search_rows(3)
                if len(again) == 1 and self._row_fits(self._row_text(again[0]), must_contain):
                    visible, texts = again, [self._row_text(again[0])]
                else:
                    self._last_failure_hint = (
                        f"The only patient SIS showed for '{must_contain}' doesn't match it "
                        f"(row: {texts[0][:60]}). Not opening that chart.")
                    self.log("    ✗ The only search row is not this patient (no matching ID, "
                             "DOB or last name) — not clicking it")
                    return False
            if self._dob_conflict(texts[0], dob, must_contain):
                return False
            self.driver.execute_script("arguments[0].click();", visible[0])
            return True
        hits = [el for el, text in zip(visible, texts) if self._row_is_patient(text, must_contain)]
        if len(hits) == 1:
            if self._dob_conflict(texts[visible.index(hits[0])], dob, must_contain):
                return False
            self.log("    ✓ Picked the only search row that matches this patient")
            self.driver.execute_script("arguments[0].click();", hits[0])
            return True
        preview = " | ".join(text[:60] for text in texts[:6])
        self._last_failure_hint = f"Several patients came up for '{must_contain}'. Rows: {preview}"
        self.log("    ✗ More than one patient matched — not clicking the first row")
        return False

    def _chart_conflicts_with_mrn(self, mrn):
        """True only when the open chart is labeled with a different MRN."""
        try:
            text = self.driver.find_element(By.TAG_NAME, "body").text or ""
        except Exception:
            return False
        labeled = []
        for found in re.findall(r"\bMRN\b\s*[:#]?\s*(\d{4,7})", text, flags=re.IGNORECASE):
            if found not in labeled:
                labeled.append(found)
        if not labeled or mrn in labeled:
            return False
        self._last_failure_hint = f"Open chart is MRN {labeled[0]}, not {mrn}."
        self.log(
            f"    ✗ This chart shows MRN {labeled[0]}, not {mrn}. "
            "Stopping so nothing is uploaded to the wrong patient."
        )
        return True

    def _chart_conflicts_with_dob(self, search_string):
        """Pathology, after opening the chart from a 'Last, First MM/DD/YYYY' search:
        True only when the page shows DOB labels and none is the searched DOB (as
        the MRN check in Records). No label, or an ID search: nothing to check."""
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})\s*$", search_string or "")
        if not m:
            return False
        want = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        try:
            text = self.driver.find_element(By.TAG_NAME, "body").text or ""
        except Exception:
            return False
        labeled = []
        for mm, dd, yy in re.findall(
                r"\b(?:DOB|D\.O\.B\.?|Date\s+of\s+Birth|Birth\s*Date)\b\s*[:#]?\s*"
                r"(\d{1,2})/(\d{1,2})/(\d{4})", text, flags=re.IGNORECASE):
            found = (int(mm), int(dd), int(yy))
            if found not in labeled:
                labeled.append(found)
        if not labeled or want in labeled:
            return False
        shown = "%02d/%02d/%04d" % labeled[0]
        self._last_failure_hint = (f"The chart that opened shows DOB {shown}, not the report's "
                                   f"{m.group(0).strip()}. Not uploading to it.")
        self.log(f"    ✗ This chart shows DOB {shown}, not {m.group(0).strip()}. "
                 "Stopping so nothing is uploaded to the wrong patient.")
        return True

    def _specimen_results_case(self, panel):
        """Which case the open Specimen Results belongs to: 'mine' (inside this
        case's block), 'other' (inside another case's block) or 'unknown'."""
        try:
            return self.driver.execute_script(
                "var b = document.getElementById('sr_add_attachment_btn');"
                "var open = b && b.closest('case-details');"
                "var mine = arguments[0].closest('case-details');"
                "if (!open || !mine) return 'unknown';"
                "return open === mine ? 'mine' : 'other';", panel) or "unknown"
        except Exception:
            return "unknown"

    def _scroll_into_panel(self, element):
        """Scroll the inner case panel, not only the window, until element is in view."""
        self.driver.execute_script(
            """
            var el = arguments[0];
            var node = el.parentElement;
            while (node && node !== document.body) {
                var style = window.getComputedStyle(node);
                var canScroll = /(auto|scroll)/.test(style.overflow + style.overflowY)
                    || node.scrollHeight > node.clientHeight + 8;
                if (canScroll && node.scrollHeight > node.clientHeight + 4) {
                    var top = el.getBoundingClientRect().top - node.getBoundingClientRect().top;
                    node.scrollTop += top - (node.clientHeight / 2) + (el.offsetHeight / 2);
                }
                node = node.parentElement;
            }
            el.scrollIntoView({block: 'center', inline: 'nearest'});
            """,
            element,
        )
