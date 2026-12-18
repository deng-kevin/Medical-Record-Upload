"""Case panels: finding the case by date (or without one), phase times, signing / closing."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)
import base64


class CasesMixin:

    # ------------------------------------------------------------------ #
    #  Profile completeness check + Sign Department (close case)          #
    # ------------------------------------------------------------------ #

    REQUIRED_ATTACHMENT_TYPES = {
        "Facesheet + receipt",
        "ID + Insurance Cards",
        "Medical Record",
        "Signed Op Note",
    }

    def _open_case_attachments(self, matched_panel):
        """Open this case panel's Attachments page (expanding the panel first when it is
        collapsed) and wait until it shows. Used by a run and by Close Unclosed Cases."""
        panel_body = matched_panel.find_elements(By.CSS_SELECTOR, ".panel-collapse")
        is_collapsed = (
            bool(matched_panel.find_elements(By.CSS_SELECTOR, "i.case-expand-icon.glyphicon-plus"))
            or (panel_body and "in" not in (panel_body[0].get_attribute("class") or "").split())
        )
        if is_collapsed:
            self.log(f"    Step 4: Expanding collapsed case panel...")
            toggle = matched_panel.find_element(By.CSS_SELECTOR, "a.accordion-toggle")
            self.driver.execute_script("arguments[0].click();", toggle)
            # Wait until this panel's Attachments button is showing (was a fixed 1 s).
            att_xpath = ".//div[@ng-click='CaseDetailsCtrl.attachmentsClick()']"
            def _panel_open(_d):
                return any(el.is_displayed()
                           for el in matched_panel.find_elements(By.XPATH, att_xpath))
            try:
                WebDriverWait(self.driver, 3, poll_frequency=0.1,
                              ignored_exceptions=(StaleElementReferenceException,)
                              ).until(_panel_open)
                time.sleep(0.2)   # let the open animation finish
            except TimeoutException:
                time.sleep(0.5)
        attachments_btn = matched_panel.find_element(
            By.XPATH, ".//div[@ng-click='CaseDetailsCtrl.attachmentsClick()']"
        )
        self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", attachments_btn)
        self.driver.execute_script("arguments[0].click();", attachments_btn)

        # Wait for the Attachments page itself (its Add Attachment button) or the
        # Un-Sign button, whichever shows first — instead of a fixed 1 s pause.
        def _attachments_page_ready(d):
            for el in (d.find_elements(By.ID, "router_unsigndep_btn")
                       + d.find_elements(By.XPATH, "//button[contains(text(), 'Add Attachment')]")):
                if el.is_displayed():
                    return True
            return False
        try:
            WebDriverWait(self.driver, 10, poll_frequency=0.1,
                          ignored_exceptions=(StaleElementReferenceException,)
                          ).until(_attachments_page_ready)
        except TimeoutException:
            pass   # the upload step below waits for Add Attachment again

    # ------------------------------------------------------------------ #
    #  The op note in SIS's physician section (Physician → Op Notes)      #
    # ------------------------------------------------------------------ #
    # SIS keeps an op note typed or dictated into SIS under the case's
    # Physician department, form "Op Notes", not in the attachment list. Each
    # note there has signedBy set once it is signed ("Signed By:" on screen).
    # The department's own check marks and form states don't follow it (a
    # signed note was seen with the form's state empty), so the notes are read.

    _PHYSICIAN_OP_NOTES_LINK_JS = r"""
        var shown = function (e) { return !!(e && e.getClientRects().length); };
        var panels = document.querySelectorAll('[ng-repeat="panel in taskPanelCtrl.panelList"]');
        var best = null;
        for (var i = 0; i < panels.length; i++) {
          var t = panels[i].querySelector('.moduleTitle');
          if (!t || t.textContent.replace(/\s+/g, ' ').trim().toLowerCase() !== 'physician') continue;
          var link = null, links = panels[i].querySelectorAll('a[id^="tpp_formname_"]');
          for (var k = 0; k < links.length; k++) {
            var n = links[k].querySelector('.form-name');
            if (n && n.textContent.replace(/\s+/g, ' ').trim().toLowerCase() === 'op notes') link = links[k];
          }
          if (!link) continue;
          var toggle = panels[i].querySelector('.outside_title') || panels[i].querySelector('a.accordion-toggle');
          var c = {link: link, toggle: toggle, linkShown: shown(link), panelShown: shown(panels[i])};
          if (!best || (c.panelShown && !best.panelShown) || (c.linkShown && !best.linkShown)) best = c;
        }
        return best;
    """

    # A note counts only when it is signed AND has real content: at least this many
    # words after its headings' colons or in free-text lines (heading names don't
    # count). A real note read on 2026-12-16 had 148; a blank template has ~0.
    OP_NOTE_MIN_WORDS = 20

    # The list holds every note, but SIS loads a note's text only for the one shown
    # (selectedItem); in the list its noteText stays null.
    _OP_NOTES_READ_JS = r"""
        var el = document.querySelector('op-notes');
        if (!el || !window.angular) return null;
        var a = angular.element(el), sc = (a.isolateScope && a.isolateScope()) || (a.scope && a.scope());
        var c = sc && sc.opNotesCtrl;
        if (!c || !Array.isArray(c.opNoteslistForCase)) return null;
        var list = c.opNoteslistForCase, signedIdx = [], sel = c.selectedItem, selIdx = -1;
        list.forEach(function (n, i) {
            if (n && n.signedBy) signedIdx.push(i);
            if (sel && n && (n === sel || (n.opNoteId != null && n.opNoteId === sel.opNoteId))) selIdx = i;
        });
        var html = sel && sel.textObject ? sel.textObject.noteText : undefined, words = 0;
        if (typeof html === 'string') {
            var d = document.createElement('div'); d.innerHTML = html;
            d.querySelectorAll('br').forEach(function (b) { b.replaceWith('\n'); });
            d.querySelectorAll('p,div,li,tr,h1,h2,h3,h4,h5,h6').forEach(function (b) { b.append('\n'); });
            d.textContent.split('\n').forEach(function (l) {
                l = l.replace(/\u00a0/g, ' ').replace(/[_]{2,}/g, ' ').replace(/\s+/g, ' ').trim();
                if (!l) return;
                var m = l.match(/^([^:]{1,40}):\s*(.*)$/);
                var body = (m ? m[2] : l).replace(/[^\w\s]/g, ' ').trim();
                if (body) words += body.split(/\s+/).length;
            });
        }
        return {count: list.length, signed: signedIdx.length, signedIdx: signedIdx, selIdx: selIdx,
                selSigned: !!(sel && sel.signedBy), textLoaded: typeof html === 'string', words: words};
    """

    def _read_op_notes(self, limit=8.0, want_idx=None):
        """Read Physician → Op Notes once it has settled: the same reading for 0.6 s,
        and the shown note's text loaded (or 6 s gone by: SIS may be slow, so the
        caller treats a signed note whose text never loaded as "can't tell").
        want_idx: wait for that note to be the one shown. None if it never loads."""
        last, since, start = None, time.time(), time.time()
        got = None
        while time.time() - start < limit:
            try:
                got = self.driver.execute_script(self._OP_NOTES_READ_JS)
            except Exception:
                got = None
            key = None if got is None else (got["count"], got["signed"], got["selIdx"],
                                             got["textLoaded"], got["words"])
            if key != last:
                last, since = key, time.time()
            # An empty list must stay empty longer: SIS may still be filling it.
            elif (got is not None and time.time() - since >= (0.6 if got["count"] else 2.5)
                  and (want_idx is None or got["selIdx"] == want_idx)
                  and (got["textLoaded"] or not got["count"] or time.time() - start >= 6)):
                return got
            time.sleep(0.1)
        return got if (got is not None and (want_idx is None or got["selIdx"] == want_idx)) else None

    # Once the whole Physician department is signed, SIS replaces its form links (Orders,
    # Op Notes, H & P) with one "Signed" link, and opening the department shows its
    # printed report (a PDF in a frame) instead of the Op Notes form.
    _PHYSICIAN_SIGNED_JS = r"""
        var panels = document.querySelectorAll('[ng-repeat="panel in taskPanelCtrl.panelList"]');
        for (var i = 0; i < panels.length; i++) {
          var t = panels[i].querySelector('.moduleTitle');
          if (!t || t.textContent.replace(/\s+/g, ' ').trim().toLowerCase() !== 'physician') continue;
          if (!panels[i].getClientRects().length || !panels[i].querySelector('#tpp_signed_link')) continue;
          return panels[i].querySelector('.outside_title') || panels[i].querySelector('a.accordion-toggle');
        }
        return null;
    """
    _PRINT_FRAME_JS = ("var f = document.querySelector('iframe#reportViewer');"
                       "return f && f.getClientRects().length ? (f.getAttribute('src') || '') : '';")
    _PRINT_READ_JS = r"""
        var src = arguments[0], done = arguments[arguments.length - 1];
        fetch(src.split('#')[0]).then(function (r) { return r.arrayBuffer(); }).then(function (b) {
            var a = new Uint8Array(b), s = '';
            for (var i = 0; i < a.length; i += 32768) s += String.fromCharCode.apply(null, a.subarray(i, i + 32768));
            done(btoa(s));
        }).catch(function () { done(null); });
    """

    @staticmethod
    def _op_notes_in_report(text):
        """The op notes in the Physician department's printed report (its text, laid out):
        [(signed, words of content), ...]. A note runs from its "Op Notes:" line to its own
        "Electronically Signed By: <name>, <date>" line; reaching another part of the report
        first means it has no signature. Words are counted as in the Op Notes form."""
        notes, words, inside = [], 0, False
        for line in (text or "").replace("\r", "").replace("\f", "\n").split("\n"):
            line = re.sub(r"\s+", " ", re.sub(r"_{2,}", " ", line)).strip()
            if not line or re.match(r"Page \d+ of \d+\b", line):     # the page's own header
                continue
            start = re.match(r"Op Notes\s*:", line)
            if start or re.match(r"(?:History and Physical|(?:[\w-]+ )?Orders(?: Orders)?)$", line, re.I):
                if inside:
                    notes.append((False, words))
                inside, words = bool(start), 0
                continue
            if not inside:
                continue
            by = re.match(r"Electronically Signed By\s*:\s*(.*)$", line, re.I)
            if by:
                named = re.search(r"[A-Za-z]{2,}", by[1]) and re.search(r"\d{1,2}/\d{1,2}/\d{2,4}", by[1])
                notes.append((bool(named), words))
                inside, words = False, 0
                continue
            m = re.match(r"[^:]{1,40}:\s*(.*)$", line)
            words += len(re.sub(r"[^\w\s]", " ", m[1] if m else line).split())
        if inside:
            notes.append((False, words))
        return notes

    @staticmethod
    def _report_is_for(text, mrn, date):
        """True when the report names this MRN and this case date (those that are known)."""
        if mrn and not re.search(rf"(?<!\d){re.escape(str(mrn).strip())}(?!\d)", text):
            return False
        if date:
            mo, da, yr = (int(x) for x in date.strip().split("/"))
            found = {(int(a), int(b), int(c) % 100)
                     for a, b, c in re.findall(r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})(?!\d)", text)}
            return (mo, da, yr % 100) in found
        return True

    def _signed_physician_op_note(self, toggle, mrn=None, date=None, unsigned_ok=False):
        """The Physician department is signed: open its printed report and look for a
        signed op note with real content. True / False / None as in
        _physician_op_note_signed. The report is read in memory, never saved."""
        self._op_note_why = "the op note couldn't be read in SIS"
        before = self.driver.execute_script(self._PRINT_FRAME_JS) or ""
        self.driver.execute_script("arguments[0].click();", toggle)
        def _new_report(d):
            src = d.execute_script(self._PRINT_FRAME_JS) or ""
            return src if src.startswith("blob:") and src != before else False
        try:
            src = WebDriverWait(self.driver, 15, poll_frequency=0.2).until(_new_report)
        except TimeoutException:
            self.log("    Op note in SIS: Physician is signed, but its report did not load — can't tell")
            return None
        data = self.driver.execute_async_script(self._PRINT_READ_JS, src)
        pdf = base64.b64decode(data) if data else b""
        text = ""
        if pdf[:4] == b"%PDF":
            exe = os.path.join(self.__dict__.get("_poppler_bin") or "", "pdftotext")
            text = subprocess.run([exe, "-layout", "-enc", "UTF-8", "-", "-"], input=pdf,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  timeout=20).stdout.decode("utf-8", "replace")
        if not text.strip():
            self.log("    Op note in SIS: Physician is signed, but its report could not be read — can't tell")
            return None
        if not self._report_is_for(text, mrn, date):
            self.log("    Op note in SIS: the Physician report doesn't show this MRN and case date — can't tell")
            return None
        self._op_note_why = None
        notes = self._op_notes_in_report(text)
        signed = [w for s, w in notes if s]
        if not notes:
            self.log("    Op note in SIS: Physician is signed, but its report has no op note")
        elif not signed and unsigned_ok:
            words = max(w for _s, w in notes)
            if words >= self.OP_NOTE_MIN_WORDS:
                self.log(f"    ✓ Op note in SIS: NOT signed, {words} words, in the signed Physician report — "
                         f"accepted (you ticked unsigned op notes)")
                return True
            self.log(f"    Op note in SIS: the unsigned op note in the Physician report has only {words} "
                     f"word(s) of content (at least {self.OP_NOTE_MIN_WORDS} needed) — not counted")
        elif not signed:
            self.log(f"    Op note in SIS: {len(notes)} op note(s) in the signed Physician report, none signed")
        elif max(signed) < self.OP_NOTE_MIN_WORDS:
            self.log(f"    Op note in SIS: the signed op note in the Physician report has only {max(signed)} "
                     f"word(s) of content (at least {self.OP_NOTE_MIN_WORDS} needed) — not counted")
        else:
            self.log(f"    ✓ Op note in SIS: signed, {max(signed)} words, in the signed Physician report")
            return True
        return False

    def _physician_op_note_signed(self, mrn=None, date=None, unsigned_ok=False):
        """On a case's own pages (its Attachments, for example): open Physician → Op
        Notes and tell whether a signed op note with real content is there. True: at
        least one note is signed and has OP_NOTE_MIN_WORDS words or more. False: the
        notes were read and none is (empty list, unsigned, or signed but blank).
        None: it couldn't be told (no Physician section, the list never loaded) —
        a case is never closed on None.
        unsigned_ok (ticked by the user in Close Unclosed Cases): a note with enough
        words counts without a signature too."""
        self._op_note_why = None
        try:
            found = self.driver.execute_script(self._PHYSICIAN_OP_NOTES_LINK_JS)
            if not found or not found.get("link"):
                signed = self.driver.execute_script(self._PHYSICIAN_SIGNED_JS)
                if signed:
                    return self._signed_physician_op_note(signed, mrn, date, unsigned_ok)
                self.log("    Op note in SIS: no Physician → Op Notes on this case's page")
                return None
            link = found["link"]
            if not found.get("linkShown") and found.get("toggle"):
                self.driver.execute_script("arguments[0].click();", found["toggle"])
                self._wait_until(lambda: link.is_displayed(), 3.0, settle=0.2)
            self.driver.execute_script("arguments[0].click();", link)
            got = self._read_op_notes()
            if got is None:
                self.log("    Op note in SIS: Physician → Op Notes did not load — can't tell")
                return None
            if not got["count"]:
                self.log("    Op note in SIS: Physician → Op Notes is empty")
                return False
            if not got["signed"] and not unsigned_ok:
                self.log(f"    Op note in SIS: {got['count']} op note(s) in Physician → Op Notes, none signed yet")
                return False
            # The shown note first, then each other signed one (its tab is clicked).
            first_sel = got["selIdx"]         # the note open at first (got changes below)
            order = sorted(got["signedIdx"], key=lambda i: i != first_sel)
            kind = "signed op note(s)"
            if unsigned_ok:                   # then the ones not signed
                order += sorted(set(range(got["count"])) - set(order), key=lambda i: i != first_sel)
                kind = "op note(s)"
            shown, best, unread = first_sel, 0, 0
            for i in order:
                if i != shown:
                    tabs = self.driver.find_elements(
                        By.CSS_SELECTOR, '[ng-repeat="item in opNotesCtrl.opNoteslistForCase"]')
                    if i >= len(tabs):
                        continue
                    self.driver.execute_script("arguments[0].click();", tabs[i])
                    got = self._read_op_notes(limit=8.0, want_idx=i)
                    shown = i
                    if got is None:            # its tab never loaded: can't be judged
                        unread += 1
                        continue
                if unsigned_ok and not got["selSigned"] and got["words"] >= self.OP_NOTE_MIN_WORDS:
                    self.log(f"    ✓ Op note in SIS: NOT signed, {got['words']} words, in Physician → Op Notes — "
                             f"accepted (you ticked unsigned op notes)")
                    return True
                if got["selSigned"] and got["words"] >= self.OP_NOTE_MIN_WORDS:
                    self.log(f"    ✓ Op note in SIS: signed, {got['words']} words, in Physician → Op Notes")
                    return True
                if (got["selSigned"] or unsigned_ok) and not got["textLoaded"]:
                    unread += 1
                    continue
                best = max(best, got["words"] if got["selSigned"] or unsigned_ok else 0)
            if unread:
                # A note whose text never loaded can't be judged: never closed on it.
                self._op_note_why = "op note text didn't load in SIS"
                self.log(f"    Op note in SIS: {len(order)} {kind} in Physician → Op Notes, but "
                         f"the text of {unread} didn't load in SIS — can't tell (left open; Close "
                         f"Unclosed Cases looks again)")
                return None
            self.log(f"    Op note in SIS: {len(order)} {kind} in Physician → Op Notes, but "
                     f"{'it' if len(order) == 1 else 'each'} has only {best} word(s) of content "
                     f"(at least {self.OP_NOTE_MIN_WORDS} needed) — not counted")
            return False
        except Exception as e:
            self.log(f"    Op note in SIS: could not read Physician → Op Notes "
                     f"({error_detail(e)}) — can't tell")
            return None

    def check_profile_complete(self, wait):
        """Read all attachment type labels currently shown in the Attachments
        panel and return (is_complete, found_types, missing_types).

        Selector rationale: each row in the attachments table has a
        <td class="attached-value file-type"> cell whose inner span
        (class="ng-binding ng-isolate-scope") holds the plain-text type name,
        as confirmed by the rendered DOM."""
        try:
            found = self._visible_attachment_types()
            missing = self.REQUIRED_ATTACHMENT_TYPES - found
            is_complete = len(missing) == 0
            return is_complete, found, missing
        except Exception as e:
            self.log(f"      ✗ Could not read attachment types: {e}")
            return False, set(), self.REQUIRED_ATTACHMENT_TYPES.copy()

    def _find_panel_by_date(self, target_date, closest_fallback=False):
        """The case panel dated target_date (MM/DD/YYYY), or None. Opens the Past
        cases section first if it is closed.

        Several cases on that date (one canceled and rebooked, for example): a case
        that isn't canceled is used, the one with the most recorded, so files never
        go to a canceled case while a live one has the same date. Only canceled
        cases on that date: the first one, as before, with a warning.

        closest_fallback=True (Pathology): no case on that date → the nearest
        case that isn't canceled, within 7 days."""
        try:
            target = self._parse_mdy(target_date)
            cases = [c for c in self._case_panels_with_dates() if c["date"]]
            same = [c for c in cases if c["date"] == target]
            if same:
                live = [c for c in same if not c["canceled"]]
                if live:
                    if len(same) > 1:
                        self.log(f"    {len(same)} cases on {target_date}"
                                 + (f" ({len(same) - len(live)} canceled)" if len(live) < len(same) else "")
                                 + " — using the one with the most recorded")
                    return max(live, key=lambda c: c["score"])["panel"]
                self.log(f"    ⚠ The only case on {target_date} is canceled — using it")
                return same[0]["panel"]

            if closest_fallback and target:
                from datetime import date as _date
                # Not a case booked for later: the specimen was taken already.
                live = [c for c in cases if not c["canceled"] and c["date"] <= _date.today()]
                if live:
                    near = min(live, key=lambda c: abs((c["date"] - target).days))
                    gap = abs((near["date"] - target).days)
                    if gap > 7:
                        self.log(f"    ✗ Closest case is {near['text']}, {gap} days from "
                                 f"{target_date} — not using it")
                        return None
                    self.log(f"    ⚠ No exact match for {target_date} — using closest panel: "
                             f"{near['text']} ({gap}d)")
                    return near["panel"]
            return None
        except Exception as e:
            self.log(f"    ⚠ _find_panel_by_date error: {e}")
            return None

    def _most_recent_case_panel(self):
        """Newest case on screen, not after today (a case booked for later is never
        the one being uploaded for). Used only when the facesheet has no printed date."""
        try:
            self._open_past_cases()
            newest = None
            newest_dt = None
            newest_text = None
            from datetime import datetime
            today = datetime.now().replace(hour=23, minute=59, second=59)
            later = 0
            for panel in self.driver.find_elements(By.CSS_SELECTOR, ".panel-default.ng-isolate-scope"):
                try:
                    if any(
                        b.text.strip().lower() == "canceled"
                        for b in panel.find_elements(By.CSS_SELECTOR, ".canceled-badge")
                    ):
                        continue
                    spans = panel.find_elements(By.CSS_SELECTOR, ".row.date-info span.ng-binding")
                    if not spans:
                        continue
                    text = spans[0].text.strip()
                    dt = datetime.strptime(text, "%m/%d/%Y")
                except Exception:
                    continue
                if dt > today:
                    later += 1
                    continue
                if newest_dt is None or dt > newest_dt:
                    newest, newest_dt, newest_text = panel, dt, text
            if later:
                self.log(f"    ({later} case(s) dated after today left out: booked for later)")
            if newest_text:
                # Two cases on that date: the one the later steps (Un-Sign, close)
                # find by this date, so the files and the close go to the same case.
                same = self._find_panel_by_date(newest_text)
                if same is not None:
                    newest = same
            return newest, newest_text
        except Exception as e:
            self.log(f"    ⚠ _most_recent_case_panel error: {e}")
            return None, None

    def _check_all_phase_times(self, root=None):
        """Return True if all 6 time slots (Start+End for Pre-Operative, Operative,
        and Recovery) are filled in. Empty slots have the 'not-started' CSS class
        and no visible text. root: this case's block, so another case's times on
        the page never decide; the whole page only when the block shows none."""
        try:
            sel = (By.CSS_SELECTOR, "table.module-times td.time-data")
            cells = root.find_elements(*sel) if root is not None else []
            if not cells:          # the block shows no times table: the page's
                cells = self.driver.find_elements(*sel)
            if len(cells) < 6:     # some missing: never complete (no Override)
                return False
            for cell in cells:
                classes = cell.get_attribute("class") or ""
                # textContent, not .text: .text is blank while the panel is still
                # opening (not on screen yet), which read a complete case as incomplete.
                if "not-started" in classes or not (cell.get_attribute("textContent") or "").strip():
                    return False
            return True
        except Exception:
            return False

    def _phase_time_gaps(self, root=None):
        """How many of the case's phase time slots are empty: (empty, total, names).
        names: each empty slot's column heading (and row label) when SIS's table
        has them, letters only; [] when it has none (then only the count is told)."""
        js = r"""
            var root = arguments[0] || document;
            var cells = root.querySelectorAll('table.module-times td.time-data');
            if (cells.length === 0) cells = document.querySelectorAll('table.module-times td.time-data');
            var clean = function (t) {
                return (t || '').replace(/[^A-Za-z \-]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 24);
            };
            var out = {total: cells.length, empty: 0, names: []};
            Array.prototype.forEach.call(cells, function (c) {
                var empty = c.classList.contains('not-started') || !(c.innerText || '').trim();
                if (!empty) return;
                out.empty++;
                var table = c.closest('table'), name = '';
                var head = table && (table.querySelector('thead tr') || table.querySelector('tr th') &&
                                     table.querySelector('tr th').parentElement);
                if (head && head !== c.parentElement && head.cells[c.cellIndex])
                    name = clean(head.cells[c.cellIndex].innerText);
                var first = c.parentElement && c.parentElement.cells[0];
                if (first && first !== c && !first.classList.contains('time-data'))
                    name = (clean(first.innerText) + ' ' + name).trim();
                if (name) out.names.push(name);
            });
            return out;"""
        try:
            r = self.driver.execute_script(js, root) or {}
            empty, total = int(r.get("empty") or 0), int(r.get("total") or 0)
            names = [str(n) for n in (r.get("names") or []) if str(n).strip()]
            if len(names) != empty:
                names = []            # not every slot named: the count alone, no guess
            return empty, total, names
        except Exception:
            return 0, 0, []

    def _phase_gap_note(self, root=None):
        """'2 of 6 empty: Recovery End, …' (or just '2 of 6 empty'), or ''."""
        empty, total, names = self._phase_time_gaps(root)
        if not empty or not total:
            return ""
        return f"{empty} of {total} empty" + (": " + ", ".join(names) if names else "")

    def _open_past_cases(self):
        """Open the patient page's Past cases section if it is closed, and wait until
        it reads open (its icon turns from + to −), at most the old fixed 0.5 s.
        Nothing to do when there is no Past section or it is open already."""
        try:
            toggle = self.driver.find_element(By.CSS_SELECTOR, "h4.past-future-title")
            icon = toggle.find_element(By.CSS_SELECTOR, "i.glyphicon")
            if "glyphicon-plus" not in (icon.get_attribute("class") or ""):
                return
            self.driver.execute_script("arguments[0].click();", toggle)
        except Exception:
            return
        def opened():
            icon = self.driver.find_element(By.CSS_SELECTOR, "h4.past-future-title i.glyphicon")
            return "glyphicon-plus" not in (icon.get_attribute("class") or "")
        self._wait_until(opened, 0.5, settle=0.15)

    def _wait_until(self, ready, limit, settle=0.2):
        """Poll ready() until it is True, then wait `settle` s; at most `limit` s in
        all (the fixed pause this replaces). An error in ready() counts as not yet.
        Returns the seconds waited."""
        t0 = time.time()
        while time.time() - t0 < limit:
            try:
                if ready():
                    time.sleep(min(settle, max(0.0, limit - (time.time() - t0))))
                    return time.time() - t0
            except Exception:
                pass
            time.sleep(0.1)
        return time.time() - t0

    def _wait_case_summary(self, leaving, limit=1.5, steady=0.4):
        """After the home button: return once the case summary is proven ready (the
        Add Attachment button `leaving` is gone and the case list's dates are
        there and unchanged for `steady` s), else after `limit` s, the old fixed
        pause. Without `leaving` there is no proof: the full pause. Returns the
        seconds waited."""
        t0 = time.time()
        if leaving is None:
            time.sleep(limit)
            return limit
        gone, last, since = False, None, None
        while time.time() - t0 < limit:
            if not gone:
                try:
                    gone = not leaving.is_displayed()
                except Exception:          # removed from the page: stale
                    gone = True
            if gone:
                try:
                    dates = tuple(c["text"] for c in self._case_panels_with_dates())
                except Exception:
                    dates = ()
                if dates and any(dates):
                    if dates != last:
                        last, since = dates, time.time()
                    elif time.time() - since >= steady:
                        return time.time() - t0
            time.sleep(0.1)
        return time.time() - t0

    def _sign_modal_text(self):
        """Text of the sign-error dialog that contains the Override button."""
        try:
            text = self.driver.execute_script("""
                var btn = document.querySelector("[data-test-id='sign-modal-override-btn']");
                if (!btn) return '';
                var node = btn;
                var best = '';
                while (node) {
                    // Past the dialog once a case panel is inside: every panel has a
                    // "Specimen Results" button, which must not be read as the error.
                    if (node.querySelector && node.querySelector('case-details, .panel-default')) break;
                    var t = (node.innerText || '').trim();
                    if (/specimen|mandatory|department/i.test(t) && t.length < 900) {
                        best = t;
                        break;
                    }
                    node = node.parentElement;
                }
                if (!best) {
                    var modal = btn.closest('.modal');
                    best = modal ? (modal.innerText || '') : '';
                }
                return (best || '').slice(0, 800);
            """) or ""
        except Exception:
            return ""
        # The dialog's own button labels come last in its text ("…: Order Signature
        # OverrideOK"): not part of SIS's message.
        return re.sub(r"(?:\s*(?:Override|OK|Cancel|Close))+\s*$", "", text).strip()

    def _click_sign_popup_ok(self):
        """Click OK on the missing-mandatory-fields popup. Never clicks Override."""
        try:
            ok_btn = WebDriverWait(self.driver, 4).until(
                EC.element_to_be_clickable(
                    (By.CSS_SELECTOR, "[ng-click='ErrorNotificationCtrl.okClicked()']")
                )
            )
            self.driver.execute_script(
                "angular.element(arguments[0]).triggerHandler('click');", ok_btn
            )
            time.sleep(0.6)
            return
        except TimeoutException:
            pass
        self.driver.execute_script("""
            var btn = document.querySelector("[data-test-id='sign-modal-override-btn']");
            var root = btn ? (btn.closest('.modal') || document.body) : document.body;
            var nodes = root.querySelectorAll('button, a.btn, [role="button"]');
            for (var i = 0; i < nodes.length; i++) {
                var label = (nodes[i].innerText || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                if (label === 'ok') {
                    angular.element(nodes[i]).triggerHandler('click');
                    return;
                }
            }
        """)
        time.sleep(0.6)

    def _click_sign_confirmation_no(self):
        """The Yes/No confirmation can stay open under the error popup. Click No."""
        try:
            no_btn = WebDriverWait(self.driver, 4).until(
                EC.element_to_be_clickable((By.ID, "unsign_no_btn"))
            )
            self.driver.execute_script(
                "angular.element(arguments[0]).triggerHandler('click');", no_btn
            )
            time.sleep(0.4)
            self.log("    — Yes/No confirmation dismissed (No clicked).")
        except TimeoutException:
            pass

    def _present_within(self, locator, seconds):
        """True if an element matching locator is in the page within `seconds`."""
        try:
            WebDriverWait(self.driver, seconds, poll_frequency=0.1).until(
                EC.presence_of_element_located(locator))
            return True
        except TimeoutException:
            return False

    def _case_shows_signed(self, case_root, target_date):
        """True when this case's block on the page reads 'Case Signed' (the header
        turns from orange 'Case Not Signed' to green 'Case Signed' after Yes).
        Re-finds the block by date if SIS re-drew the page."""
        def _signed(el):
            text = (el.text or "").lower()
            return "case signed" in text and "not signed" not in text
        if case_root is not None:
            try:
                return _signed(case_root)
            except StaleElementReferenceException:
                pass
            except Exception:
                return False
        if not target_date:
            return False
        try:
            panel = self._find_panel_by_date(target_date)
            if not panel:
                return False
            root = self.driver.execute_script("return arguments[0].closest('case-details')", panel) or panel
            return _signed(root)
        except Exception:
            return False

    def sign_department(self, wait, mrn, target_date=None):
        """Close the case by following the correct 3-step SIS flow:
          1. Click the Facesheet home button to navigate to the case summary view.
          2. Click the sign/pencil icon (date-matched panel when target_date is set).
          3. Click Yes to confirm.
          4. If SIS shows an error modal:
               - "Cannot sign / another user editing" → click OK, return False
               - The message lists Specimen Results → click OK (do not Override), return False
               - All 3 phases have Start+End times → click Override (force-sign) → True
               - Phase times incomplete → click OK, click No on confirmation → False

        target_date: MM/DD/YYYY string (Date of Service from OCR) — used to find the correct
                     case panel when multiple cases exist for the same patient.
        Returns True if the case was signed successfully (with or without override).
        Returns False if any required button was not found or the case could not be signed.
        Sets self._last_sign_incomplete when the case stays open because a
        department (such as Specimen Results) is still unsigned.
        """
        self._last_sign_incomplete = None
        self._last_close_note = None   # why it stayed open, for the unclosed-cases list
        if not re.fullmatch(r"\s*\d{1,2}/\d{1,2}/\d{4}\s*", target_date or ""):
            # Without the case's date (or with "--", "N/A" in its place) the right sign icon can't be told apart, and the
            # icon is a sign/un-sign toggle: the first one on the page could reopen a
            # signed case, or close another one.
            self.log("    Close case: the case's date is not known — not closing it (close it in SIS)")
            self._last_close_note = "The case's date could not be read"
            return False
        try:
            # Step 1: Click the Facesheet home button to get to the case summary
            # On the chart's case summary already (Close Unclosed Cases and the close
            # retry open the patient there): SIS has no home button on that page.
            # Whichever shows first: the home button (on another page of the chart) or
            # the summary's case panels with no home button. A one-time look could miss
            # a summary still being drawn and then wait 8 s for a button it never has.
            def _where(d):
                return d.execute_script("""
                    var vis = function (e) { return !!(e && e.offsetParent); };
                    if (vis(document.getElementById('facesheet-home-button'))) return 'home';
                    var p = document.querySelectorAll('.panel-default.ng-isolate-scope');
                    for (var i = 0; i < p.length; i++) if (vis(p[i])) return 'summary';
                    return false;""")
            try:
                where = WebDriverWait(self.driver, 8).until(_where)
            except TimeoutException:
                where = None              # neither: the home button wait below says so
            on_summary = where == "summary"
            if on_summary:
                self.log("    Close case: already on the case summary")
            else:
                self.log(f"    Close case: clicking Facesheet home button...")
                home_btn = WebDriverWait(self.driver, 8).until(
                    EC.element_to_be_clickable((By.ID, "facesheet-home-button"))
                )
                # The page being left (Attachments' Add Attachment button, or the Op Notes
                # form after the op note check), to see it go.
                def _shown(el):
                    try:
                        return el.is_displayed()
                    except StaleElementReferenceException:   # redrawn meanwhile: not it
                        return False
                leaving = [el for el in self.driver.find_elements(
                    By.XPATH, "//button[contains(text(), 'Add Attachment')]")
                    + self.driver.find_elements(By.TAG_NAME, "op-notes")
                    + self.driver.find_elements(By.ID, "reportViewer") if _shown(el)]
                self.driver.execute_script("arguments[0].click();", home_btn)
                waited = self._wait_case_summary(leaving[0] if leaving else None)
                self.log(f"    Close case: case summary ready ({waited:.1f}s)")

            # Locate the correct sign icon, scoped to the date-matched panel when possible
            sign_icon_el = None
            case_root = None   # this case's block on the page, used to see "Case Signed"
            if target_date:
                sign_panel = self._find_panel_by_date(target_date)
                if sign_panel:
                    self.log(f"    Close case: found panel for date {target_date}")
                    # Expand the panel accordion if collapsed — older cases are minimized by default
                    panel_body = sign_panel.find_elements(By.CSS_SELECTOR, ".panel-collapse")
                    is_collapsed = (
                        bool(sign_panel.find_elements(By.CSS_SELECTOR, "i.case-expand-icon.glyphicon-plus"))
                        or (panel_body and "in" not in (panel_body[0].get_attribute("class") or "").split())
                    )
                    if is_collapsed:
                        self.log(f"    Close case: Expanding collapsed case panel...")
                        toggle = sign_panel.find_element(By.CSS_SELECTOR, "a.accordion-toggle")
                        self.driver.execute_script("arguments[0].click();", toggle)
                        # Open once the panel reads open (was a fixed 1 s).
                        self._wait_until(lambda: bool(sign_panel.find_elements(
                            By.CSS_SELECTOR, ".panel-collapse.in")), 1.0)
                    # The sign icon lives in the case-details parent component,
                    # NOT inside the accordion panel — walk up to case-details first.
                    case_details_el = self.driver.execute_script(
                        "return arguments[0].closest('case-details')", sign_panel
                    )
                    search_root = case_details_el if case_details_el else sign_panel
                    case_root = search_root
                    icons = search_root.find_elements(By.ID, "cdetails_unsign_icon")
                    if icons:
                        sign_icon_el = icons[0]
                        self.log(f"    Close case: sign icon located in case-details element")
                else:
                    # Never the first sign icon on the page: it may be another case.
                    self.log(f"    Close case: ⚠ The {target_date} case could not be found again — "
                             "not closing it (close it in SIS)")
                    return False

            # Already closed (by hand in SIS, or by an earlier attempt): the sign icon
            # is a sign/un-sign toggle, so clicking it now could reopen the case.
            if case_root is not None and self._case_shows_signed(case_root, target_date):
                self.log(f"    ✓ The {target_date} case already reads 'Case Signed' — not clicking the sign icon")
                return True

            # Whether all 3 phases have Start+End times (decides whether Override is
            # allowed), read on this case after it is expanded.
            has_all_times = self._check_all_phase_times(case_root)
            gaps = "" if has_all_times else self._phase_gap_note(case_root)
            if has_all_times:
                self.log(f"    ✓ All 3 phases have Start/End times — will override if validation error appears")
            else:
                self.log(f"    — Phase times incomplete{' (' + gaps + ')' if gaps else ''} — "
                         f"will not override validation errors")

            # Step 2: Click the sign pencil icon to open the confirmation popup
            self.log(f"    Close case: clicking Sign Case icon...")
            if sign_icon_el is None:
                # Only this case's own icon (the first on the page may be another case's).
                def _own_icon(d):
                    for el in case_root.find_elements(By.ID, "cdetails_unsign_icon"):
                        if el.is_displayed():
                            return el
                    return False
                sign_icon_el = WebDriverWait(self.driver, 8).until(_own_icon)
            self.driver.execute_script(
                "angular.element(arguments[0]).triggerHandler('click');", sign_icon_el
            )

            # Check for "cannot sign — another user is editing" error modal.
            # It appears instead of the Yes/No popup, so wait for WHICHEVER shows
            # first (up to the same 4 s as before) rather than always waiting 4 s.
            err_sel = (By.CSS_SELECTOR, "[data-test-id='error_notification_message']")
            def _error_or_yes(d):
                if d.find_elements(*err_sel):
                    return "error"
                for el in d.find_elements(By.ID, "unsign_yes_btn"):
                    if el.is_displayed() and el.is_enabled():
                        return "yes"
                return False
            try:
                first = WebDriverWait(self.driver, 4, poll_frequency=0.1,
                                      ignored_exceptions=(StaleElementReferenceException,)
                                      ).until(_error_or_yes)
            except TimeoutException:
                first = None
            # Give a late error notification one short last look before going on.
            if first != "error" and self._present_within(err_sel, 0.3):
                first = "error"
            try:
                if first != "error":
                    raise TimeoutException("no cannot-sign error")
                # The box shows before SIS fills in its message: wait for the text.
                err_text, deadline = "", time.time() + 1.5
                while True:
                    try:
                        err_text = (self.driver.execute_script(
                            "var e = document.querySelector(\"[data-test-id='error_notification_message']\");"
                            "return e ? (e.innerText || e.textContent || '') : '';") or "").strip()
                    except Exception:
                        err_text = ""
                    if err_text or time.time() > deadline:
                        break
                    time.sleep(0.1)
                self.log(f"    ⚠ Sign blocked by SIS: {err_text or '(SIS gave no message)'}")
                self._last_close_note = (
                    "Specimen Results not completed" if re.search(r"specimen\s+results", err_text, re.I)
                    else ("blocked by SIS: " + re.sub(r"\s+", " ", err_text)[:70]) if err_text
                    else None)        # no message: a plain error (retried at the end of the run)
                ok_btn = WebDriverWait(self.driver, 5).until(
                    EC.element_to_be_clickable(
                        (By.CSS_SELECTOR, "[ng-click='ErrorNotificationCtrl.okClicked()']")
                    )
                )
                self.driver.execute_script(
                    "angular.element(arguments[0]).triggerHandler('click');", ok_btn
                )
                time.sleep(0.5)
                return False
            except TimeoutException:
                pass  # No "cannot sign" modal — proceed to Yes click

            # Step 3: Click Yes to confirm signing
            self.log(f"    Close case: clicking Yes...")
            yes_btn = WebDriverWait(self.driver, 8).until(
                EC.element_to_be_clickable((By.ID, "unsign_yes_btn"))
            )
            yes_btn.click()

            # Step 4: Check if SIS raised an error modal (missing/unfinished items).
            # The Override button (data-test-id="sign-modal-override-btn") is the
            # most reliable indicator — it only renders when the error modal is present.
            # Instead of always waiting 5.5 s for an error that usually never comes,
            # stop as soon as EITHER the error appears OR this case's block on the
            # page reads "Case Signed". If neither shows within the same 5.5 s as
            # before, the old rule applies (no error = closed).
            override_sel = (By.CSS_SELECTOR, "[data-test-id='sign-modal-override-btn']")
            def _error_or_signed(d):
                if d.find_elements(*override_sel):
                    return "error"
                if self._case_shows_signed(case_root, target_date):
                    return "signed"
                return False
            try:
                outcome = WebDriverWait(self.driver, 5.5, poll_frequency=0.2,
                                        ignored_exceptions=(StaleElementReferenceException,)
                                        ).until(_error_or_signed)
            except TimeoutException:
                outcome = None
            if outcome == "signed" and self._present_within(override_sel, 0.3):
                outcome = "error"   # an error that arrived at the same moment wins
            try:
                if outcome != "error":
                    if outcome == "signed":
                        self.log(f"    Close case: page shows 'Case Signed'")
                    raise TimeoutException("no sign error modal")
                modal_text = self._sign_modal_text()
                if modal_text:
                    self.log(f"    ⚠ Sign popup: {modal_text[:180].replace(chr(10), ' ')}")
                else:
                    self.log(
                        f"    ⚠ SIS raised a validation error for MRN {mrn} "
                        f"(missing or unfinished items)."
                    )

                # Unsigned Specimen Results. OK closes the popup. Do not Override.
                if re.search(r"specimen\s+results", modal_text, re.IGNORECASE):
                    self._last_sign_incomplete = "Specimen Results"
                    self._last_close_note = "Specimen Results unsigned"
                    self.log(
                        "    — Specimen Results still unsigned. Clicking OK. "
                        "Logged as an incomplete case. The case will not be signed."
                    )
                    self._click_sign_popup_ok()
                    self._click_sign_confirmation_no()
                    return False

                if has_all_times:
                    # All phase times are present — use Override to force-sign the case
                    self.log(f"    — All phase times filled: clicking Override to sign case...")
                    override_btn = WebDriverWait(self.driver, 5).until(
                        EC.element_to_be_clickable(
                            (By.CSS_SELECTOR, "[data-test-id='sign-modal-override-btn']")
                        )
                    )
                    self.driver.execute_script(
                        "angular.element(arguments[0]).triggerHandler('click');", override_btn
                    )
                    # Saved once the Override box is gone and the case reads "Case
                    # Signed" (was a fixed 1.5 s; still at most that).
                    self._wait_until(lambda: not self.driver.find_elements(*override_sel)
                                     and self._case_shows_signed(case_root, target_date), 1.5, settle=0.3)
                    self.log(f"    ✓ Case signed via override for MRN {mrn}")
                    return True

                # Phase times incomplete — dismiss the error modal and give up
                self.log(f"    — Phase times incomplete: dismissing error modal (not overriding).")
                self._click_sign_popup_ok()
                self._click_sign_confirmation_no()
                self.log(f"    — Case NOT closed for MRN {mrn}: validation errors + incomplete phase times.")
                self._last_close_note = ("phase times not all filled" + (f": {gaps}" if gaps else "")
                                         + " (SIS validation error)")
                return False

            except TimeoutException:
                # No error modal — case signed successfully
                self.log(f"    ✓ Case closed successfully for MRN {mrn}")
                return True

        except TimeoutException as e:
            # A wait that runs out has no message ("Message: "): the step is the
            # "Close case: …" line just above in the log.
            detail = error_detail(e)
            if detail == "SIS didn't answer in time":
                detail = ""
            self.log(
                f"    ⚠ Close case timed out for MRN {mrn} — "
                f"a required button was not found or not clickable"
                + (f". Detail: {detail}" if detail else "")
            )
            return False
        except Exception as e:
            self.log(f"    ✗ Close case error for MRN {mrn}: {e}")
            return False

    # ── Close Unclosed Cases ─────────────────────────────────────────────
    @staticmethod
    def _reason_group(reason):
        """A left-open reason's main part: "phase times not all filled: 2 of 6
        empty (SIS validation error)" -> "phase times not all filled"."""
        return re.split(r"[:(]", reason or "(no reason noted)")[0].strip() or "(no reason noted)"

    def _unclosed_summary(self, items=None):
        """For the button's tooltip: how many cases are open, by reason (most first)."""
        items = self._load_unclosed() if items is None else items
        if not items:
            return ""
        counts = {}
        for e in items:
            g = self._reason_group(e.get("reason"))
            counts[g] = counts.get(g, 0) + 1
        rows = [f"  {n}  {g}" for g, n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]
        return (f"{len(items)} case(s) left open by earlier runs:\n" + "\n".join(rows)
                + "\nClick to pick which to close.")

    def _close_unclosed_cases(self):
        """Main thread (the button): pick from the cases runs couldn't close, then
        close the picked ones in the background, as a run (Stop works)."""
        if self.__dict__.get("_run_active") or self.__dict__.get("_checking"):
            messagebox.showinfo("Close Unclosed Cases", "Wait until the run or Check Files has "
                                "finished, then click Close Unclosed Cases again.")
            return
        if self._after_show_in_sis(self._close_unclosed_cases):
            return
        items = self._load_unclosed()
        if not items:
            messagebox.showinfo("Close Unclosed Cases", "There are no unclosed cases.")
            return
        if not self._browser_alive():
            self._browser_closed_at_start()
            return
        chosen = self._pick_unclosed(sorted(items, key=lambda e: e.get("when", "")))
        if not chosen:
            return
        unsigned_ok = bool(self.__dict__.get("_accept_unsigned"))
        def go():
            self.processing = True
            self._stop_reason = ""
            self._set_processing_state(True)
            threading.Thread(target=self._close_cases_worker, args=(chosen, unsigned_ok), daemon=True).start()
        # A row's SIS button may still be opening a chart: start once it has.
        if not self._after_show_in_sis(go):
            go()

    def _pick_unclosed(self, items):
        """Checklist of unclosed cases, all ticked. Returns the ticked ones ([] = Cancel).
        A row's Delete takes that case off the list at once (Undo delete puts it back)."""
        items = list(items)
        dlg = tk.Toplevel(self.root)
        dlg.title("Close Unclosed Cases")
        dlg.transient(self.root)
        dlg.grab_set()
        ttk.Label(dlg, justify=tk.LEFT, wraplength=820, text=(
            "Every case a run has left open, from any run or session, oldest first. Clear "
            "History doesn't remove them; a case leaves this list once it is closed. A case "
            "left open for its op note is closed only if SIS now has a signed op note (an "
            "attachment, or under Physician → Op Notes); otherwise it stays here. Untick any "
            "case that should stay open anyway. SIS opens that patient in Chrome to look first. "
            "Delete takes a case off this list without closing it, for one that will never have "
            "an op note; nothing changes in SIS.")).pack(anchor=tk.W, padx=12, pady=(12, 6))
        frame = ttk.Frame(dlg)
        frame.pack(fill=tk.BOTH, expand=True, padx=12)
        # One checkbox per case, in a scrolling area (a long list stays usable).
        area = tk.Text(frame, width=110, height=min(14, len(items)) + 1, wrap=tk.NONE,
                       borderwidth=0, relief=tk.FLAT, highlightthickness=1,
                       highlightbackground="#d9d9d9", highlightcolor="#d9d9d9",
                       background=dlg.cget("background"), cursor="arrow")
        bar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=area.yview)
        area.config(yscrollcommand=bar.set)
        area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        bar.pack(side=tk.LEFT, fill=tk.Y)
        ticks = []
        count = ttk.Label(dlg)
        def show_count():
            count.config(text=f"{sum(v.get() for v in ticks)} of {len(items)} ticked")
        def add_row(e, var):
            # Look at the patient in SIS first (opens the chart only).
            area.window_create(tk.END, window=ttk.Button(
                area, text="SIS", width=4,
                command=lambda e=e: self._show_in_sis(e["mrn"], parent=dlg)), padx=2)
            area.window_create(tk.END, window=ttk.Button(
                area, text="Delete", width=7, command=lambda e=e: delete(e)), padx=2)
            area.window_create(tk.END, window=ttk.Checkbutton(
                area, variable=var, command=show_count,
                text=f"MRN {e['mrn']}  ·  case {e['date']}  ·  {e.get('file', '')}  ·  "
                     f"{e.get('reason', '')}" + (f"  ·  left open {e['when']}" if e.get("when") else "")))
            area.insert(tk.END, "\n")
        def show_rows():
            """Draw the rows again (after Delete or Undo), staying at the same place."""
            top = area.yview()[0]
            area.config(state=tk.NORMAL)
            area.delete("1.0", tk.END)        # its rows' buttons go with it
            for e, var in zip(items, ticks):
                add_row(e, var)
            if not items:
                area.insert(tk.END, "No cases left on the list.")
            area.config(state=tk.DISABLED)
            area.yview_moveto(top)
            show_count()
            show_choices()
            close_btn.state(["!disabled"] if items else ["disabled"])
            undo_btn.state(["!disabled"] if deleted else ["disabled"])
        deleted = []          # (place, case, its tick), newest last
        def delete(e):
            if self._delete_unclosed(e):
                k = next(i for i, x in enumerate(items) if x is e)
                deleted.append((k, items.pop(k), ticks.pop(k)))
                show_rows()
            else:
                messagebox.showwarning("Close Unclosed Cases", "The list couldn't be changed just "
                                       "now, so the case is still on it. Try again.", parent=dlg)
        def undo():
            if deleted and self._restore_unclosed(deleted[-1][1]):
                k, e, var = deleted.pop()
                items.insert(k, e)
                ticks.insert(k, var)
                show_rows()
        for e in items:
            ticks.append(tk.BooleanVar(value=True))
            add_row(e, ticks[-1])
        # The height above is in text lines; a checkbox row can be taller (the
        # Windows 11 look's are about twice as tall). Fit up to 14 rows.
        try:
            boxes = area.window_names()
            row_h = max(area.nametowidget(b).winfo_reqheight() for b in boxes) if boxes else 0
            line_h = tkfont.nametofont(area.cget("font")).metrics("linespace")
            if row_h > line_h > 0:
                area.config(height=-(-min(14, len(items)) * row_h // line_h) + 1)
        except Exception:
            pass
        area.config(state=tk.DISABLED)
        tools = ttk.Frame(dlg)
        tools.pack(fill=tk.X, padx=12, pady=(6, 0))
        count.pack(in_=tools, side=tk.LEFT)
        count.lift(tools)     # made before this row: keep it above it, not hidden under it
        show_count()
        # Copy the ticked cases' MRNs (once each), to look them up in SIS.
        def copy_mrns():
            mrns = list(dict.fromkeys(e["mrn"] for e, v in zip(items, ticks) if v.get()))
            if not mrns:
                copy_btn.config(text="Nothing ticked")
            else:
                dlg.clipboard_clear()
                dlg.clipboard_append(", ".join(mrns))
                copy_btn.config(text=f"Copied {len(mrns)} MRN(s) ✓")
            dlg.after(2500, lambda: copy_btn.winfo_exists() and copy_btn.config(text="Copy MRNs"))
        copy_btn = ttk.Button(tools, text="Copy MRNs", command=copy_mrns)
        copy_btn.pack(side=tk.RIGHT)
        undo_btn = ttk.Button(tools, text="Undo delete", command=undo)
        undo_btn.state(["disabled"])
        undo_btn.pack(side=tk.RIGHT, padx=(0, 6))
        # A list with more than one reason: tick only the cases left open for one,
        # e.g. only those waiting for an op note.
        # Grouped by the reason's main part: "phase times not all filled: 2 of 6
        # empty" and "…: 1 of 6 empty" are one choice.
        group = self._reason_group
        keys, which = [], None
        def show_choices():
            """The reasons still on the list, with their counts (the ticks stay as they are)."""
            if which is None:
                return
            was = keys[which.current()] if keys else None
            reasons = {}
            for e in items:
                reasons[group(e.get("reason"))] = reasons.get(group(e.get("reason")), 0) + 1
            by_count = sorted(reasons.items(), key=lambda kv: -kv[1])
            keys[:] = [None] + [r for r, _ in by_count]
            which.config(values=[f"All ({len(items)})"] + [f"{r} ({n})" for r, n in by_count])
            which.current(keys.index(was) if was in keys else 0)
        if len({group(e.get("reason")) for e in items}) > 1:
            which = ttk.Combobox(tools, state="readonly", width=34)
            show_choices()
            def only(_event=None):
                want = keys[which.current()]
                for e, v in zip(items, ticks):
                    v.set(want is None or group(e.get("reason")) == want)
                show_count()
            which.bind("<<ComboboxSelected>>", only)
            which.pack(side=tk.RIGHT, padx=(0, 12))
            ttk.Label(tools, text="Tick only:").pack(side=tk.RIGHT, padx=(0, 4))
        # Off each time the window opens: closing on an unsigned op note is the user's call
        # for this pass, never a standing setting.
        self._accept_unsigned = False
        unsigned = tk.BooleanVar(value=False)
        if any("op note" in (e.get("reason") or "") for e in items):
            ttk.Checkbutton(dlg, variable=unsigned, text=(
                f"Also accept op notes that aren't signed (at least {self.OP_NOTE_MIN_WORDS} words of text; "
                "this time only)")).pack(anchor=tk.W, padx=12, pady=(8, 0))
        picked = []
        def go():
            self._accept_unsigned = bool(unsigned.get())
            picked.extend(e for e, v in zip(items, ticks) if v.get())
            dlg.destroy()
        def tick(on):
            for v in ticks:
                v.set(on)
            show_count()
        row = ttk.Frame(dlg)
        row.pack(fill=tk.X, padx=12, pady=12)
        ttk.Button(row, text="Tick all", command=lambda: tick(True)).pack(side=tk.LEFT)
        ttk.Button(row, text="Untick all", command=lambda: tick(False)).pack(side=tk.LEFT, padx=6)
        ttk.Button(row, text="Cancel", command=dlg.destroy).pack(side=tk.RIGHT)
        close_btn = ttk.Button(row, text="Close ticked cases", command=go)
        close_btn.pack(side=tk.RIGHT, padx=6)
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.wait_window()
        return picked

    def _close_cases_worker(self, chosen, unsigned_ok=False):
        """Run thread: close each picked case; closed ones leave the list.
        unsigned_ok: the user ticked "Also accept op notes that aren't signed"."""
        closed, failed = 0, []
        try:
            self.log("")
            self._log_banner(f"CLOSE UNCLOSED CASES  ·  {len(chosen)} case(s)  ·  "
                             f"started {time.strftime('%H:%M')}")
            if unsigned_ok:
                self.log("Op notes that aren't signed are accepted this time (ticked in the window)")
            more = {"unsigned_ok": True} if unsigned_ok else {}
            for i, e in enumerate(chosen, 1):
                if not self.processing:
                    break
                # The reason is why it was left open before, not what happens now:
                # each case ends with its own result line.
                self.log(f"\n[{i}/{len(chosen)}] MRN {e['mrn']}  ·  case {e['date']}  ·  "
                         f"{e.get('file', '')}  (left open earlier: {e.get('reason') or 'unknown'})")
                if self._close_one_case(e["mrn"], e["date"],
                                        check_op_note="op note" in (e.get("reason") or ""), **more):
                    closed += 1
                    self._forget_unclosed(e["mrn"], e["date"])
                    self.log("    → Closed — taken off the list")
                else:
                    # Keep the list's reason current (e.g. op note found now, but
                    # Specimen Results still open).
                    note = self.__dict__.get("_last_close_note")
                    if note and note != e.get("reason"):
                        self._set_unclosed_reason(e["mrn"], e["date"], note)
                    failed.append(dict(e, reason=note or e.get("reason") or "could not close (error)"))
                    self.log(f"    → Still open: {failed[-1]['reason']} (stays on the list)")
                    if self._stop_if_browser_gone():
                        break
            stopped = not self.processing
            left = len(chosen) - closed - len(failed)
            # Each case still open, with why, so the log needn't be read for it.
            shown = [f"  • MRN {f['mrn']} · {f['date']}: {f['reason']}" for f in failed[:10]]
            if len(failed) > 10:
                shown.append(f"  … and {len(failed) - 10} more (see the log)")
            head = f"Closed {closed} of {len(chosen)} case(s)."
            open_note = f"{len(failed)} still open (they stay in the list)" if failed else ""
            not_tried = (f"{left} not tried ({self.__dict__.get('_stop_reason') or 'stopped'})."
                         if stopped and left else "")
            self.log("\n" + " ".join(x for x in (head, open_note and open_note + ".", not_tried) if x))
            text = (head + (f"\n\n{open_note}:\n" + "\n".join(shown) if failed else "")
                    + (f"\n\n{not_tried}" if not_tried else ""))
            self._ui(messagebox.showinfo, "Close Unclosed Cases", text)
        except Exception as e:
            self.log(f"ERROR: Close Unclosed Cases stopped: {short_error(e)}")
            self.log(f"    Where: {short_trace()}")
            self._log_file_only(traceback.format_exc())
        finally:
            self.processing = False
            self._ui(self._set_processing_state, False)

    def _retry_failed_closes(self):
        """End of a Records run: each case whose closing failed with an error (SIS
        slow, a pop-up in the way) is tried once more, without asking. A case that
        closes leaves the 'Case not closed' list; the rest stay for Close Unclosed
        Cases. Cases left open for a reason (a missing file) are not tried."""
        todo = list(self.__dict__.get("_close_retry") or [])
        self._close_retry = []
        if not todo or not self.processing:
            return
        self.log(f"\n{'='*60}")
        self.log(f"AUTOMATIC CLOSE RETRY: {len(todo)} case(s) that failed to close, each tried once more")
        self.log(f"{'='*60}")
        self._ui(self._set_title_progress, "Retrying closes")
        for mrn, date, fn in todo:
            if not self.processing:
                break
            self.log(f"\n  Close retry — MRN {mrn}, case {date} ({fn})")
            if self._close_one_case(mrn, date):
                self._forget_unclosed(mrn, date)
                self._close_case_failures = [f for f in self._close_case_failures if f != (mrn, fn)]
                self.log("  ✓ Closed on the retry")
            else:
                self.log("  ✗ Still not closed — it stays in Close Unclosed Cases")
                note = self.__dict__.get("_last_close_note")
                if note:
                    self._set_unclosed_reason(mrn, date, note)
                    self.__dict__.setdefault("_close_why", {})[(mrn, fn)] = note
                if self._stop_if_browser_gone():
                    break

    def _close_one_case(self, mrn, date, check_op_note=False, unsigned_ok=False):
        """Open the patient by MRN and close the case dated `date`, with the same
        rules as a run (Override only when all phase times are filled). True when closed.

        check_op_note (a case left open for its op note): first open the case and look
        for a Signed Op Note attachment, then for a signed op note in Physician → Op
        Notes. With neither, the case is left open (it stays in the list).
        unsigned_ok: an op note there with enough words counts without a signature."""
        try:
            wait = WebDriverWait(self.driver, 15)
            self._last_failure_hint = ""
            self._last_close_note = None
            self._dismiss_blockers()
            box = self._click_search_box(wait)
            box.send_keys(Keys.CONTROL + 'a')
            box.send_keys(Keys.DELETE)
            box.send_keys(mrn)
            if not self._click_search_result(wait, mrn):
                self.log(f"    ✗ Could not open the patient with MRN {mrn}")
                return False
            self._wait_chart(EC.element_to_be_clickable(
                (By.XPATH, "//div[@ng-click='CaseDetailsCtrl.attachmentsClick()']")))
            if self._chart_conflicts_with_mrn(mrn):
                return False
            if check_op_note and not self._op_note_ready(date, mrn, unsigned_ok):
                self._last_close_note = self.__dict__.get("_op_note_why") or "no signed op note yet"
                return False
            if self.sign_department(wait, mrn, target_date=date):
                return True
            reason = getattr(self, "_last_sign_incomplete", None)
            if reason:
                self.log(f"    ✗ Not closed: {reason} still unsigned in SIS")
            return False
        except Exception as e:
            self.log(f"    ✗ Could not close MRN {mrn}, case {date}: {error_detail(e)}")
            return False

    def _op_note_ready(self, date, mrn=None, unsigned_ok=False):
        """Close Unclosed Cases, for a case left open for its op note: True when the
        case dated `date` now has a Signed Op Note attachment or a signed op note in
        Physician → Op Notes. Logs why not otherwise."""
        self._op_note_why = None
        panel = self._find_panel_by_date(date)
        if not panel:
            self._log_open_panel_dates()
            self.log(f"    ✗ No case dated {date} on this patient — not closed")
            return False
        self._open_case_attachments(panel)
        if "Signed Op Note" in self._visible_attachment_types():
            self.log("    ✓ A Signed Op Note is attached now")
            return True
        if self._physician_op_note_signed(mrn, date, unsigned_ok):
            return True
        if self.__dict__.get("_op_note_why"):
            self.log(f"    ✗ Can't tell ({self._op_note_why}) — left open, try again later")
        else:
            self.log(f"    ✗ No {'op note with text' if unsigned_ok else 'signed op note yet'} "
                     f"(attachment or Physician → Op Notes) — left open")
        return False

    def _log_open_panel_dates(self):
        dates = []
        try:
            panels = self.driver.find_elements(By.CSS_SELECTOR, ".panel-default.ng-isolate-scope")
            for panel in panels:
                spans = panel.find_elements(By.CSS_SELECTOR, ".row.date-info span.ng-binding")
                if spans and spans[0].text.strip():
                    dates.append(spans[0].text.strip())
        except Exception:
            pass
        if dates:
            self.log("    Cases on screen: " + ", ".join(dates))
        else:
            self.log("    No dated case panels were readable on screen")
        return dates

    def _case_panels_with_dates(self):
        """Every case panel on the patient page: panel, date, canceled, activity score."""
        self._open_past_cases()
        # One browser call for every panel (a patient may have many past cases, and
        # this runs up to three times per patient); the loop below is the fallback.
        try:
            rows = self.driver.execute_script(
                """
                return Array.from(document.querySelectorAll('.panel-default.ng-isolate-scope')).map(function (p) {
                    var d = p.querySelector('.row.date-info span.ng-binding');
                    var canceled = Array.from(p.querySelectorAll('.canceled-badge')).some(function (b) {
                        return (b.innerText || '').trim().toLowerCase() === 'canceled'; });
                    var score = p.querySelectorAll('th.phase-of-care.completed').length
                              + p.querySelectorAll('td.time-data:not(.not-started)').length;
                    return [p, d ? (d.innerText || '').trim() : '', canceled, score];
                });""")
            if isinstance(rows, list) and all(isinstance(r, list) and len(r) == 4 for r in rows):
                return [{"panel": p, "text": t, "date": self._parse_mdy(t), "canceled": bool(c),
                         "score": int(n)} for p, t, c, n in rows]
        except Exception:
            pass
        cases = []
        for panel in self.driver.find_elements(By.CSS_SELECTOR, ".panel-default.ng-isolate-scope"):
            try:
                spans = panel.find_elements(By.CSS_SELECTOR, ".row.date-info span.ng-binding")
                text = spans[0].text.strip() if spans else ""
                canceled = any(b.text.strip().lower() == "canceled"
                               for b in panel.find_elements(By.CSS_SELECTOR, ".canceled-badge"))
                score = (len(panel.find_elements(By.CSS_SELECTOR, "th.phase-of-care.completed"))
                         + len(panel.find_elements(By.CSS_SELECTOR, "td.time-data:not(.not-started)")))
            except Exception:       # a panel that changed or can't be read: skip it
                continue
            cases.append({"panel": panel, "text": text, "date": self._parse_mdy(text),
                          "canceled": canceled, "score": score})
        return cases

    def _pick_case_without_date(self, file_path):
        """No readable collected date: choose the case from the chart itself.
        Cases that did not happen (canceled, in the future, nothing recorded) are
        out. The report's Reported / Sign-out date only rules out cases AFTER it
        (a report can't come before its procedure). The most recent remaining case
        is used, and the file is flagged in the results window for a check."""
        from datetime import date as _date
        cases = self._case_panels_with_dates()
        today = _date.today()
        usable = [c for c in cases if not c["canceled"] and c["date"] and c["date"] <= today]
        happened = [c for c in usable if c["score"] > 0] or usable
        report = self._parse_mdy(self.report_date_cache.get(file_path))
        pool = happened
        if report:
            before = [c for c in happened if c["date"] <= report]
            if before:
                pool = before
            else:
                self.log(f"    Step 3: No case on or before the report date "
                         f"{report:%m/%d/%Y} — ignoring that limit")
        search = getattr(self, "_current_search_string", "")
        if not pool:
            panel = self._pick_best_case_panel()
            self.log("    Step 3: No dated case found — using the most active case panel")
            self._no_date_picks[file_path] = ("(undated)", max(0, len(cases) - 1), search)
            return panel
        pool.sort(key=lambda c: c["date"], reverse=True)
        pick = pool[0]
        others = len(pool) - 1
        why = ["no readable collected date", "most recent case that took place"]
        if report:
            why.append(f"not after the report date {report:%m/%d/%Y}")
        self.log(f"    Step 3: Using the {pick['text']} case ({'; '.join(why)})"
                 + (f" — {others} other case(s) also possible" if others else ""))
        self._no_date_picks[file_path] = (pick["text"], others, search)
        return pick["panel"]

    def _pick_best_case_panel(self):
        """When a patient has multiple appointment panels on screen, return the
        best one to interact with.

        Selection rules (in order):
          1. Skip any panel whose badge reads 'Canceled'.
          2. Among the remainder, score each panel by the number of
             phase-of-care columns that have class 'completed' (actual
             Start / End times have been recorded there).
          3. Return the highest-scoring panel.
          4. Fall back to the first panel if every panel was cancelled or
             if only one panel exists.
        """
        try:
            panels = self.driver.find_elements(
                By.CSS_SELECTOR, ".panel-default.ng-isolate-scope"
            )
            if not panels:
                return None

            best_panel = None
            best_score = -1

            for panel in panels:
                # Detect cancelled badge
                try:
                    badges = panel.find_elements(By.CSS_SELECTOR, ".canceled-badge")
                    if any(b.text.strip().lower() == "canceled" for b in badges):
                        self.log(f"      (case panel: Canceled — skipping)")
                        continue
                except Exception:
                    pass

                # Score: completed phase columns + time-data cells that aren't not-started
                try:
                    completed_phases = len(panel.find_elements(
                        By.CSS_SELECTOR, "th.phase-of-care.completed"
                    ))
                    completed_times = len(panel.find_elements(
                        By.CSS_SELECTOR, "td.time-data:not(.not-started)"
                    ))
                    score = completed_phases + completed_times
                except Exception:
                    score = 0

                self.log(f"      (case panel: score={score} — active)")
                if score > best_score:
                    best_score = score
                    best_panel = panel

            if best_panel is None:
                self.log(f"      ⚠ All case panels are cancelled or unscored — using first panel")
                best_panel = panels[0]

            return best_panel

        except Exception as e:
            self.log(f"      ⚠ _pick_best_case_panel error: {e}")
            return None
