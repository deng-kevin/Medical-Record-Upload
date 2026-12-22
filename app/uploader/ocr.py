"""Reading scanned PDFs: Tesseract, the column reader, dates, OCR debug and the replay recording."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)


class _PerThread:
    """A value that belongs to the thread that set it.

    Check Files reads several scans at once. Each reading keeps its in-between
    results here (the text it saw, the dates and IDs it found), so readings
    running side by side never overwrite each other. A run reads and uses
    them on its own single thread, exactly as before."""

    def __init__(self, default=None):
        self.default = default

    def __set_name__(self, owner, name):
        self.name = name

    @staticmethod
    def _store(obj):
        return obj.__dict__.setdefault("_per_thread_ocr", threading.local())

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        return getattr(self._store(obj), self.name, self.default)

    def __set__(self, obj, value):
        setattr(self._store(obj), self.name, value)


class OcrMixin:

    # One copy per reading thread (see _PerThread)
    _ocr_pdf_path = _PerThread()
    _ocr_tape = _PerThread()
    _last_ocr_text = _PerThread("")
    _last_ocr_text_raw = _PerThread("")
    _ocr_column_notes = _PerThread()
    _structured_dos = _PerThread()
    _structured_dob = _PerThread()
    _structured_name = _PerThread()
    _dos_ranked = _PerThread()
    _structured_chart_id = _PerThread()
    _structured_collected = _PerThread()
    _collected_ranked = _PerThread()
    _structured_report_date = _PerThread()
    # The mode a reading thread works in, set by the thread itself, so it never
    # asks the window (a Tk call from a reading thread waits for the window's
    # thread, and after the window is closed it would wait forever).
    _scan_mode = _PerThread()
    # The pages last rendered by this thread, (pdf, settings, images): a second
    # read of the same page (the full page after the top half) isn't rendered again.
    _page_cache = _PerThread()

    def extract_mrn_from_pdf(self, pdf_path):
        """Read the MRN that sits next to an MRN label. Returns None rather than a guess."""
        self._structured_dos = None
        self._structured_dob = None
        self._structured_name = None
        self._dos_ranked = []
        self._ocr_pdf_path = pdf_path
        self._ocr_begin(pdf_path)
        try:
            # The top half first: on every facesheet the MRN sits at 18-20% of the
            # page and the Date of Service at 34-37% (68 saved real facesheets), and
            # Tesseract reads half a page in ~57% of the time (20 more: same MRN and
            # date as the full page on all). Anything missing: the whole page, as before.
            lines = self._read_pdf_lines(pdf_path, max_pages=1, top=0.5)
            date_lines = None       # the page the date is read from, when not `lines`
            top_has_mrn = bool(lines and _mrn_from_lines(lines)[0])
            if not (top_has_mrn and _date_from_lines(
                    lines, _DOS_LABEL_RE, avoid_res=(_DOB_LABEL_RE, _COLLECTED_LABEL_RE))[0]):
                top_lines, top_text = lines, self._ocr_text_state()
                lines = self._read_pdf_lines(pdf_path, max_pages=1)
                if top_has_mrn and not (lines and _mrn_from_lines(lines)[0]):
                    # The whole page lost the MRN the top half had (lines grouped
                    # differently): the top half's MRN, the whole page's date.
                    self.log("    The whole-page read lost the MRN the top half had — keeping that one")
                    date_lines, lines = lines, top_lines
                    self._ocr_text_state(top_text)
            if not (lines and _mrn_from_lines(lines)[0]):
                # Second look before anyone is asked: the same page, despeckled.
                kept = self._ocr_text_state()
                again = self._read_pdf_lines(pdf_path, max_pages=1, despeckle=True)
                if again and _mrn_from_lines(again)[0]:
                    self.log("    No MRN on the first read; found on a second, despeckled read")
                    lines = again
                else:
                    self._ocr_text_state(kept)    # the text shown and searched is what was used
            if not lines:
                return None
            mrn, ranked = _mrn_from_lines(lines)
            dos, dos_ranked = _date_from_lines(
                date_lines or lines, _DOS_LABEL_RE, avoid_res=(_DOB_LABEL_RE, _COLLECTED_LABEL_RE)
            )
            self._structured_dos = dos
            self._dos_ranked = dos_ranked
            # The facesheet's DOB, to check the MRN against the patient SIS shows for it.
            try:
                self._structured_dob = _patient_dob(lines)
            except Exception:
                self._structured_dob = None
            self._structured_name = _facesheet_name(lines)
            self._note_ocr_candidates("MRN candidates", ranked)
            self._note_ocr_candidates("Date of Service candidates", dos_ranked)
            if mrn:
                where = next((c["where"] for c in ranked if c["value"] == mrn), "")
                self.log(f"    MRN {mrn} taken from the label line: {where}")
                return mrn
            self.log("    No single MRN sat next to an MRN label — not guessing.")
            if ranked:
                shown = ", ".join(f"{c['value']} (score {c['score']})" for c in ranked[:4])
                self.log(f"    Rejected MRN candidates: {shown}")
            return None
        except Exception as e:
            self.log(f"ERROR: OCR failed for {pdf_path}: {short_error(e)}")
            return None
        finally:
            self._page_cache = None    # the page image (~25 MB) isn't kept after the read

    def _tesseract_lines(self, image, psm=6):
        """One Tesseract pass → lines of words. Recorded for the OCR replay set;
        during a replay the recorded result is returned instead."""
        replay = getattr(self, "_ocr_replay", None)
        if replay is not None:
            key = [psm, list(image.size)]
            for rec in replay["ocr"]:
                if not rec.get("_used") and [rec["psm"], rec["size"]] == key:
                    rec["_used"] = True
                    return json.loads(json.dumps(rec["lines"]))
            # A top crop of a page recorded whole (saved before reads were cropped):
            # the recorded lines that lie inside the crop. The whole-page record stays
            # unused, for the full read that may follow.
            for rec in replay["ocr"]:
                if (not rec.get("_used") and rec["psm"] == psm and rec["size"][0] == image.size[0]
                        and rec["size"][1] > image.size[1]):
                    return [json.loads(json.dumps(ln)) for ln in rec["lines"]
                            if ln.get("top", 0) + ln.get("h", 0) <= image.size[1]]
            replay["misses"] += 1
            return []
        lines = self._tesseract_read(image, psm)
        tape = getattr(self, "_ocr_tape", None)
        if tape is not None:
            tape["ocr"].append({"psm": psm, "size": list(image.size), "lines": lines})
        return lines

    def _pdf_pages(self, pdf_path, gray=False, **kw):
        """pdf2image pages. Recorded (sizes only) for the OCR replay set; a replay
        gets blank pages of the same sizes, so every crop comes out the same.
        gray: Poppler renders straight to gray, 25% faster. On gray scans that is
        pixel-for-pixel what color -> convert("L") gives (12 of 12 real Pathology
        scans); on a color page it can differ by a few grey levels, so Records
        (facesheets, never checked here) keeps rendering in color."""
        try:
            st = os.stat(pdf_path)
            key = (pdf_path, st.st_size, st.st_mtime, gray, tuple(sorted(kw.items())))
        except OSError:
            key = (pdf_path, None, None, gray, tuple(sorted(kw.items())))
        cached = self._page_cache
        if cached and cached[0] == key:
            return cached[1]
        images = self._render_pages(pdf_path, gray, **kw)
        self._page_cache = (key, images) if images else None
        return images

    def _render_pages(self, pdf_path, gray, **kw):
        replay = getattr(self, "_ocr_replay", None)
        if replay is not None:
            from PIL import Image
            for rec in replay["pages"]:
                if not rec.get("_used") and rec["kw"] == kw:
                    rec["_used"] = True
                    return [Image.new("RGB", tuple(size), "white") for size in rec["sizes"]]
            replay["misses"] += 1
            return []
        ready = self.__dict__.get("_poppler_ready")
        if ready is not None:
            ready.wait(300)           # the program's own Poppler is still being unpacked
        bin_dir = self.__dict__.get("_poppler_bin")
        extra = {"poppler_path": bin_dir} if bin_dir else {}
        if gray:
            extra["grayscale"] = True
        images = pdf2image.convert_from_path(pdf_path, **kw, **extra)
        tape = getattr(self, "_ocr_tape", None)
        if tape is not None:
            tape["pages"].append({"kw": kw, "sizes": [list(i.size) for i in images]})
        return images

    def _ocr_begin(self, pdf_path):
        """Start recording the OCR of one file (not during a replay)."""
        self._page_cache = None        # a new file: no page kept from the last one
        if getattr(self, "_ocr_replay", None) is not None:
            return
        self._ocr_tape = {"pages": [], "ocr": []}
        # setdefault: several reading threads may get here at the same moment
        self.__dict__.setdefault("_ocr_tapes", {})[pdf_path] = self._ocr_tape

    def _note_ocr_read(self, pdf_path, result, date):
        """What the OCR read for this file, before any correction."""
        self.__dict__.setdefault("_ocr_reads", {})[pdf_path] = {"result": result, "date": date}
        story = self._story(pdf_path)
        story["read"], story["read_date"] = result, date
        story["current"] = story["current"] or result

    def _replay_dir(self):
        return os.path.join(self._data_dir, "ocr_replay")

    def _save_replay(self, pdf_path, worked, worked_date):
        """After a successful upload: keep this file's recorded OCR with what the
        OCR read and what actually found the patient. Local only (git-ignored),
        newest 500 kept. Never raises."""
        self._note_outcome(pdf_path, "uploaded", worked, worked_date)
        try:
            tape = getattr(self, "_ocr_tapes", {}).get(pdf_path)
            if not tape or not tape.get("ocr"):
                return
            import hashlib
            folder = self._replay_dir()
            os.makedirs(folder, exist_ok=True)
            st = os.stat(pdf_path) if os.path.exists(pdf_path) else None
            ident = f"{os.path.basename(pdf_path)}|{st.st_size if st else ''}|{int(st.st_mtime) if st else ''}"
            name = hashlib.sha1(ident.encode("utf-8")).hexdigest()[:16] + ".json"
            read = getattr(self, "_ocr_reads", {}).get(pdf_path, {})
            record = {
                "version": 1,
                "mode": self._scan_mode or self.mode.get(),
                "file": os.path.basename(pdf_path),
                "saved": time.strftime("%Y-%m-%d %H:%M"),
                "read": read.get("result"),
                "read_date": read.get("date"),
                "worked": worked,
                "worked_date": worked_date,
                "corrected": bool(worked) and (read.get("result") or "") != worked,
                "steps": [text for _t, text in self._story(pdf_path)["steps"]],
                "tape": tape,
            }
            tmp = os.path.join(folder, name + ".tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(record, fh)
            os.replace(tmp, os.path.join(folder, name))
            saved = sorted((os.path.getmtime(os.path.join(folder, f)), f)
                           for f in os.listdir(folder) if f.endswith(".json"))
            for _, old in saved[:-500]:
                os.remove(os.path.join(folder, old))
        except Exception:
            pass

    def _tesseract_read(self, image, psm=6):
        """One Tesseract pass → lines of words, top-to-bottom, left-to-right."""
        data = pytesseract.image_to_data(
            image,
            output_type=pytesseract.Output.DICT,
            config=f"--oem 1 --psm {psm}",
        )
        words = []
        texts = data.get("text") or []
        for i, raw in enumerate(texts):
            text = (raw or "").strip()
            if not text:
                continue
            try:
                conf = float(data["conf"][i])
            except (TypeError, ValueError, KeyError, IndexError):
                conf = -1
            if conf < 0:
                continue
            try:
                top = int(data["top"][i])
                left = int(data["left"][i])
                height = int(data["height"][i]) or 12
            except (TypeError, ValueError, KeyError, IndexError):
                continue
            words.append({"text": text, "left": left, "top": top, "h": height})
        words.sort(key=lambda w: (w["top"], w["left"]))
        lines = []
        for word in words:
            placed = False
            for line in lines:
                slack = max(12, int(0.55 * max(word["h"], line["h"])))
                if abs(word["top"] - line["anchor"]) <= slack:
                    line["words"].append(word)
                    line["h"] = max(line["h"], word["h"])
                    placed = True
                    break
            if not placed:
                lines.append({"anchor": word["top"], "top": word["top"], "h": word["h"], "words": [word]})
        for line in lines:
            line["words"].sort(key=lambda w: w["left"])
            line["text"] = " ".join(w["text"] for w in line["words"])
        lines.sort(key=lambda ln: ln["anchor"])
        return lines

    def _erase_table_rules(self, image):
        """Whiten long rules so the text inside a boxed header can be read."""
        gray = image.convert("L")
        if getattr(self, "_ocr_replay", None) is not None:
            return gray            # replay pages are blank; the size is all that matters
        from PIL import Image
        w, h = gray.size
        small = gray.resize((max(1, w // 3), max(1, h // 3)))
        sw, sh = small.size
        # Rows and columns are found on a third-size copy; the work runs in
        # Pillow and in bytes methods (compiled code), not pixel by pixel.
        dark = bytes(1 if v < 100 else 0 for v in range(256))
        rows = small.tobytes().translate(dark)
        horiz = [rows[y * sw:(y + 1) * sw].count(1) > sw * 0.62 for y in range(sh)]
        cols = small.transpose(Image.Transpose.TRANSPOSE).tobytes().translate(dark)
        vert = [max(map(len, cols[x * sh:(x + 1) * sh].split(b"\x00"))) > sh * 0.07
                for x in range(sw)]
        # Whiten: rows first (pixels darker than 190), then columns (darker than 180)
        row_white = [255 if v < 190 else v for v in range(256)]
        col_white = [255 if v < 180 else v for v in range(256)]
        for y in (y for y, hit in enumerate(horiz) if hit):
            box = (0, int(y * h / sh), w, min(h, int((y + 1) * h / sh) + 2))
            gray.paste(gray.crop(box).point(row_white), box)
        for x in (x for x, hit in enumerate(vert) if hit):
            box = (int(x * w / sw), 0, min(w, int((x + 1) * w / sw) + 2), h)
            gray.paste(gray.crop(box).point(col_white), box)
        return gray

    def _read_header_columns(self, image):
        """OCR the top of the page as three columns, left column first."""
        wiped = self._erase_table_rules(image)
        w, h = wiped.size
        top_h = max(1, int(h * 0.42))
        top = wiped.crop((0, 0, w, top_h))
        lines = []
        # Overlap so a word sitting on a column border is not cut in half.
        for start, end in ((0.0, 0.40), (0.32, 0.70), (0.62, 1.0)):
            band = top.crop((int(w * start), 0, min(w, int(w * end) + 6), top_h))
            lines.extend(self._tesseract_lines(band, psm=6))
        return lines

    _TESSERACT_PLACES = (
        r"%ProgramFiles%\Tesseract-OCR\tesseract.exe",
        r"%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe",
        r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe",
        r"%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe",
    )

    def _find_tesseract(self):
        """The Tesseract in Settings if it is there; otherwise the usual install
        folders, then the PATH. None when it can't be found anywhere."""
        import shutil
        typed = self.tesseract_entry.get().strip().strip('"')
        if typed and os.path.isfile(typed):
            return typed
        for place in self._TESSERACT_PLACES:
            path = os.path.expandvars(place)
            if "%" not in path and os.path.isfile(path):
                return path
        return shutil.which("tesseract")

    def _reading_tools_ready(self):
        """Before Check Files or a run (main thread): Tesseract and Poppler are
        there. Without them every scan would fail to read and the user would be
        asked to type every patient by hand. A wrong Tesseract path in Settings
        is corrected when Tesseract is found elsewhere."""
        import shutil
        typed = self.tesseract_entry.get().strip()
        found = self._find_tesseract()
        if not found:
            self.log(f"⚠ Tesseract (the OCR program) was not found at {typed or '(no path)'} "
                     "or in the usual places. Install it from Setup, or set its path in Settings.")
            messagebox.showerror(
                "Tesseract not found",
                f"Tesseract, which reads the scans, was not found:\n{typed or '(no path set)'}\n\n"
                "Install it from the Setup folder, or set its path under ⚙ Settings.")
            return False
        if found != typed:
            self.tesseract_entry.delete(0, tk.END)
            self.tesseract_entry.insert(0, found)
            self.log(f"Tesseract wasn't at the path in Settings; found it at {found} and saved that.")
            self._save_settings()
        ready = self.__dict__.get("_poppler_ready")
        if (ready is not None and ready.is_set() and not self.__dict__.get("_poppler_bin")
                and not shutil.which("pdftoppm")):
            self.log("⚠ Poppler (it turns scans into pictures) is missing. "
                     "Put Poppler's Release-*.zip in the Setup folder and reopen the program.")
            messagebox.showerror(
                "Poppler missing",
                "Poppler, which turns the scans into pictures for reading, is missing.\n\n"
                "Put Poppler's Release-*.zip in the Setup folder, then reopen the program.")
            return False
        return True

    def _read_pdf_lines(self, pdf_path, max_pages, gray=False, despeckle=False, top=None):
        """OCR a PDF into lines. Contrast-boosted, with a sparse-page fallback.
        despeckle: the second look, for a scan the first read found nothing on.
        A median filter removes dots and dust (dirty glass, a faxed page) and
        keeps the strokes of the letters; no extra contrast or sharpening, which
        would turn the dots into more marks. On 60 worn copies of real
        facesheets it found the MRN on all 10 speckled ones the first read
        missed, and never read a wrong one.
        top: read only this top fraction of each page (a facesheet's first look)."""
        from PIL import ImageOps, ImageEnhance, ImageFilter
        # Read on the main thread (Check Files / Start) so reading threads don't touch the window
        pytesseract.pytesseract.tesseract_cmd = (self.__dict__.get("_tesseract_cmd")
                                                 or self.tesseract_entry.get())
        images = self._pdf_pages(pdf_path, gray=gray, first_page=1, last_page=max_pages, dpi=300)
        if not images:
            self._last_ocr_text = ""
            self._last_ocr_text_raw = ""
            return []
        all_lines = []
        raw_pages = []
        column_notes = []
        for img in images:
            if despeckle:
                gray = ImageOps.autocontrast(img.convert("L").filter(ImageFilter.MedianFilter(3)))
            else:
                gray = ImageOps.autocontrast(img.convert("L"))
                gray = ImageEnhance.Contrast(gray).enhance(2.0).filter(ImageFilter.SHARPEN)
            if top:
                gray = gray.crop((0, 0, gray.width, int(gray.height * top)))
            lines = self._tesseract_lines(gray, psm=6)
            if sum(len(ln["words"]) for ln in lines) < 12:
                alt = self._tesseract_lines(gray, psm=11)
                if sum(len(ln["words"]) for ln in alt) > sum(len(ln["words"]) for ln in lines):
                    lines = alt
            blob = "\n".join(ln.get("text") or "" for ln in lines)
            # Quest puts the name, DOB, and Patient ID in the left column.
            # Also reread when the DOB label is there but the Patient ID label is not,
            # because that label is what a mixed column read drops.
            if not _CHART_LABEL_RE.search(blob):
                col_lines = self._read_header_columns(gray)
                col_blob = "\n".join(ln.get("text") or "" for ln in col_lines)
                named = any(
                    _parse_patient_words(_patient_name_slice(ln.get("text") or "") or "")
                    for ln in col_lines
                    if _find_patient_label(ln.get("text") or "")
                )
                used = bool(_DOB_LABEL_RE.search(col_blob) or _CHART_LABEL_RE.search(col_blob) or named)
                if used:
                    lines = col_lines + lines
                # Not in the log (too cluttered); kept for the OCR debug report.
                shown = [(ln.get("text") or "").strip() for ln in col_lines[:6]]
                column_notes.append("--- Patient box read one column at a time ("
                                    + ("used" if used else "not used") + ") ---")
                column_notes += ["  " + t[:110] for t in shown if t]
            raw_pages.append("\n".join(ln["text"] for ln in lines))
            all_lines.extend(lines)
        self._ocr_pdf_path = pdf_path
        self._last_ocr_text_raw = "\n\n--- Page Break ---\n\n".join(raw_pages)
        self._ocr_column_notes = column_notes
        self._last_ocr_text = " ".join(page.replace("\n", " ") for page in raw_pages)
        return all_lines

    def _ocr_text_state(self, restore=None):
        """The last read's text (raw, flat, column notes); with `restore`, put a saved
        one back, so a read that wasn't used never shows or is searched."""
        if restore is None:
            # getattr: these are per-thread fields, not in the object's __dict__.
            return (getattr(self, "_last_ocr_text_raw", None), getattr(self, "_last_ocr_text", None),
                    getattr(self, "_ocr_column_notes", None))
        self._last_ocr_text_raw, self._last_ocr_text, self._ocr_column_notes = restore

    def _note_ocr_candidates(self, title, ranked):
        if not ranked:
            return
        rows = [f"--- {title} ---"]
        for cand in ranked[:6]:
            rows.append(f"  {cand['value']}  (score {cand['score']})  near: {cand.get('where', '')}")
        self._last_ocr_text_raw = (self._last_ocr_text_raw or "") + "\n\n" + "\n".join(rows)

    def _record_ocr_debug(self, pdf_path, result, when=None):
        """Keep what the OCR saw for this file (header lines and candidates)."""
        raw = self._last_ocr_text_raw or ""
        # The candidate notes start at the first "--- Title ---" that isn't a page break
        # (a page break would leave page 2 untrimmed among the notes).
        cut = re.search(r"\n\n--- (?!Page Break ---)", raw)
        head, sep, notes = ((raw[:cut.start()], cut.group(0), raw[cut.end():]) if cut
                            else (raw, "", ""))
        kept = []
        for line in head.splitlines():
            if not line.strip() or line.strip() == "--- Page Break ---":
                continue
            if re.search(r"\b(?:DIAGNOSIS|GROSS DESCRIPTION|MICROSCOPIC)\b", line, re.I) and len(kept) > 6:
                kept.append(line)
                break
            kept.append(line)
            if len(kept) >= 40:
                kept.append("... trimmed ...")
                break
        chart = getattr(self, "_structured_chart_id", None)
        evidence = ([f"chart ID read: {chart}"] if chart else []) + kept
        if sep:
            evidence += ("--- " + notes).splitlines()
        evidence += getattr(self, "_ocr_column_notes", None) or []
        story = self._story(pdf_path)
        story["evidence"] = evidence
        if story["read"] is None and result:
            story["read"], story["read_date"] = result, when

    # ── OCR debug report ────────────────────────────────────────────────
    # One history per scanned file: what the OCR read, every correction (by
    # you or by SIS) and what finally worked. Written to data/ocr_debug.txt
    # after Check Files and again after the run.

    def _story(self, pdf_path):
        stories = self.__dict__.setdefault("_ocr_stories", {})
        if pdf_path not in stories:
            mode = self._scan_mode
            if not mode:
                try:
                    mode = self.mode.get()
                except Exception:
                    mode = ""
            stories[pdf_path] = {"file": os.path.basename(pdf_path), "mode": mode,
                                 "read": None, "read_date": None, "current": None,
                                 "evidence": [], "steps": [], "final": None,
                                 "final_date": None, "outcome": None}
        return stories[pdf_path]

    def _note_fix(self, pdf_path, text, value=None):
        """One step in this file's history. `value` is the search / MRN now in use."""
        story = self._story(pdf_path)
        story["steps"].append((time.strftime("%H:%M"), text))
        if value:
            story["current"] = value

    def _note_outcome(self, pdf_path, outcome, value=None, date=None, note=None):
        """uploaded / skipped / left out / failed. An upload is never overwritten."""
        story = self._story(pdf_path)
        if note:
            story["steps"].append((time.strftime("%H:%M"), note))
        if story["outcome"] == "uploaded" and outcome != "uploaded":
            return
        story["outcome"] = outcome
        if outcome == "uploaded":
            story["final"], story["final_date"] = value, date
            story["current"] = value
            story["steps"].append((time.strftime("%H:%M"), f"Uploaded with: {value}"
                                   + (f"  (date {date})" if date else "")))

    @staticmethod
    def _search_parts(text):
        """'Last, First M 01/02/1950' -> {'last', 'first', 'dob'}; digits -> {'chart'}."""
        text = (text or "").strip()
        if re.fullmatch(r"\d+", text):
            return {"chart": text}
        m = re.match(r"^([^,]+),\s*(.*?)\s*(\d{1,2}/\d{1,2}/\d{4})?$", text)
        if not m:
            return {"text": text}
        return {"last": m.group(1).strip(), "first": m.group(2).strip(), "dob": m.group(3) or ""}

    @classmethod
    def _ocr_difference(cls, mode, read, final):
        """Which part of the reading was wrong, in words."""
        if not read:
            return ["OCR found nothing"]
        if not final or read.strip().casefold() == final.strip().casefold():
            return []
        if mode == "Records":
            return [f"MRN: OCR {read} -> correct {final}"]
        a, b = cls._search_parts(read), cls._search_parts(final)
        if "chart" in a and "chart" in b:
            return [f"chart ID: OCR {a['chart']} -> correct {b['chart']}"]
        if "chart" in a or "chart" in b:
            return [f"searched by {'chart ID' if 'chart' in a else 'name'} \"{read}\"; "
                    f"\"{final}\" worked"]
        if "text" in a or "text" in b:
            return [f"\"{read}\" -> \"{final}\""]
        out = []
        for key, label in (("last", "last name"), ("first", "first name"), ("dob", "DOB")):
            if a[key].casefold() != b[key].casefold():
                out.append(f"{label}: OCR \"{a[key] or '(none)'}\" -> correct \"{b[key] or '(none)'}\"")
        return out or [f"\"{read}\" -> \"{final}\""]

    def _story_verdict(self, path, story):
        """(symbol, short label, needs a look?) for one file."""
        best = story["final"] or story["current"]
        diff = self._ocr_difference(story["mode"], story["read"], best)
        picks = getattr(self, "_no_date_picks", {}) or {}
        outcome = story["outcome"]
        if outcome in ("skipped", "left out"):
            return "x", f"{outcome} by you (correct answer unknown)", True
        if outcome == "failed":
            return "x", "upload failed", True
        if diff:
            when = "uploaded" if outcome == "uploaded" else "corrected, not uploaded yet"
            return "x", f"{'; '.join(diff)} ({when})", True
        if path in picks:
            return "?", "date unreadable: the case was picked by the program", True
        if (story["read_date"] and story["final_date"]
                and story["read_date"] != story["final_date"]):
            return "?", f"date: OCR {story['read_date']} -> used {story['final_date']}", True
        if outcome == "uploaded":
            return "ok", "read right, uploaded", False
        return "ok", "read, not uploaded yet", False

    def _render_ocr_debug(self):
        stories = getattr(self, "_ocr_stories", {}) or {}
        if not stories:
            return ""
        # A copy: reading threads may add a file meanwhile (Copy OCR debug during Check Files).
        items = [(p, s, *self._story_verdict(p, s)) for p, s in list(stories.items())]
        look = [i for i in items if i[4]]
        right = [i for i in items if not i[4]]
        mode = next(iter(stories.values()))["mode"]
        mark = {"x": "[X]", "?": "[?]", "ok": "[ok]"}
        bar = "=" * 78
        line = "-" * 78
        out = [f"OCR DEBUG  /  {mode}  /  {time.strftime('%Y-%m-%d %H:%M')}  /  {len(items)} file(s)", bar,
               "For every scanned file: what the OCR read, each correction (by you or by SIS),",
               "and the answer that finally worked. Files that need a look come first.",
               "Paste it into the chat with Claude. It has patient details: share it nowhere else.",
               "", f"NEEDS A LOOK: {len(look)} of {len(items)}"]
        out += [f"  {mark[sym]:4} {s['file']:<28} {label}" for p, s, sym, label, _ in look] or ["  (none)"]
        out += ["", f"READ RIGHT: {len(right)}"]
        for p, s, sym, label, _ in right:
            date = s["final_date"] or s["read_date"] or ""
            out.append(f"  {mark[sym]:4} {s['file']:<28} {s['final'] or s['read'] or ''}"
                       + (f"  /  {date}" if date else "") + f"  /  {label}")
        for p, s, sym, label, _ in look:
            best = s["final"] or s["current"]
            out += ["", line, f"{mark[sym]} {s['file']}   {label}", line,
                    f"  OCR read:   {s['read'] or '(nothing)'}"
                    + (f"     date: {s['read_date']}" if s["read_date"] else "     date: (not read)")]
            if s["outcome"] == "uploaded":
                out.append(f"  Correct:    {best}" + (f"     date: {s['final_date']}" if s["final_date"] else "")
                           + "   (uploaded with this)")
            elif best and best != s["read"]:
                out.append(f"  Corrected:  {best}   (not uploaded yet)")
            pick = (getattr(self, "_no_date_picks", {}) or {}).get(p)
            if pick:
                out.append(f"  Case used:  {pick[0]}  ({pick[1]} other case(s) were possible)")
            diff = self._ocr_difference(s["mode"], s["read"], best)
            if diff and s["read"]:
                out.append("  Wrong part: " + "; ".join(diff))
            if s["steps"]:
                out.append("  What happened:")
                out += [f"    {t}  {text}" for t, text in s["steps"]]
            if s["evidence"]:
                out.append("  What the OCR saw:")
                out += [f"    {e}" for e in s["evidence"]]
        return "\n".join(out) + "\n"

    def _ocr_debug_path(self):
        """In app/data/, not in the scanned-files folder."""
        return os.path.join(self._data_dir, "ocr_debug.txt")

    def _report_ocr_debug_after_run(self):
        """End of a run: rewrite the report with how every file went."""
        stories = getattr(self, "_ocr_stories", {}) or {}
        if not stories:
            return
        path = self._write_ocr_debug()
        if path:
            look = sum(1 for p, s in list(stories.items()) if self._story_verdict(p, s)[2])
            self.log(f"OCR debug updated ({look} file(s) need a look): {path}")

    def _write_ocr_debug(self):
        """Write data/ocr_debug.txt. This is the file to attach."""
        text = self._render_ocr_debug()
        if not text:
            return None
        path = self._ocr_debug_path()
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            return path
        except OSError as exc:
            self.log(f"Could not write OCR debug: {exc}")
            return None

    def _copy_ocr_debug(self):
        """Copy the OCR debug report to the clipboard."""
        text = self._render_ocr_debug()
        path = self._ocr_debug_path()
        if not text and os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        if not text:
            messagebox.showinfo("OCR debug", "No scan yet. Run Check Files first.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        self.log("OCR debug copied. Paste it into the chat with Claude.")

    # Date patterns tried in priority order for each mode.
    # Each entry is a regex fragment matching the label (before the date digits).
    _DATE_COLLECTED_LABELS = [
        r'Date\s+Collected',
        r'Collection\s+Date',
        r'Collected\s*:',
        r'Procedure\s+Date',
        r'Date\s+of\s+Service',
    ]
    _DATE_OF_SERVICE_LABELS = [
        r'Date\s+of\s+Service',
        r'Procedure\s+Date',
    ]

    @staticmethod
    def _search_date(text, label_patterns):
        """Try each label pattern against text and return the first MM/DD/YYYY match,
        or None if none of the patterns match."""
        for label in label_patterns:
            m = re.search(
                rf'{label}[:\s]+(\d{{1,2}})[/\-](\d{{1,2}})[/\-](\d{{4}})',
                text, re.IGNORECASE
            )
            if m:
                return f"{int(m.group(1)):02d}/{int(m.group(2)):02d}/{m.group(3)}"
        return None

    def _extract_date_collected(self):
        """Procedure Date or Date Collected from the report. Never the file name."""
        try:
            structured = getattr(self, "_structured_collected", None)
            ranked = getattr(self, "_collected_ranked", None) or []
            if structured:
                where = ""
                for cand in ranked:
                    if cand.get("value") == structured:
                        where = cand.get("where") or ""
                        break
                self.log(
                    f"    Using report date {structured}"
                    + (f" near \"{where}\"" if where else "")
                )
                return structured
            if ranked:
                self.log("    Date collected label was unclear — not taking a random date from the page.")
            else:
                found = self._search_date(self._last_ocr_text_raw or "", self._DATE_COLLECTED_LABELS)
                if found:
                    self.log(f"    Using report date {found}")
                    return found
            return None
        except Exception:
            return None

    def _extract_date_of_service(self):
        """Date of Service printed on the facesheet. Never the file name."""
        try:
            structured = getattr(self, "_structured_dos", None)
            ranked = getattr(self, "_dos_ranked", None) or []
            if structured:
                where = ""
                for cand in ranked:
                    if cand.get("value") == structured:
                        where = cand.get("where") or ""
                        break
                self.log(
                    f"    Using report date {structured}"
                    + (f" near \"{where}\"" if where else "")
                )
                return structured
            if ranked:
                self.log("    Date of Service label was unclear — not taking a random date from the page.")
            else:
                found = self._search_date(self._last_ocr_text_raw or "", self._DATE_OF_SERVICE_LABELS)
                if found:
                    self.log(f"    Using report date {found}")
                    return found
            return None
        except Exception:
            return None
    
    # ------------------------------------------------------------------ #
    #  Path / Specimen Results workflow                                   #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _split_glued_initial(first):
        """'AnnaB' -> 'Anna B'. The report put the middle initial right after the
        first name with no space; .title() would turn it into 'Annab' and SIS
        (which lists 'ANNA B') would find nobody. Only a single capital letter
        at the end of a word with at least two lowercase letters before it."""
        return " ".join(re.sub(r"^([A-Z][a-z]{2,})([A-Z])$", r"\1 \2", w)
                        for w in (first or "").split())

    @staticmethod
    def _split_glued_surname(last):
        """'DeJesusCarranzaPreza' -> 'De Jesus Carranza Preza': some reports print a last
        name of several words as one, and SIS then finds nobody. Only with three or more
        capitalized parts; McDonald, DeLeon or a letter misread as a capital stay."""
        return " ".join(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", w)
                        if re.fullmatch(r"(?:[A-Z][a-z]+){3,}", w) else w
                        for w in (last or "").split())

    def _pathology_search_from_pdf(self, pdf_path):
        """Search text for one pathology report (see _pathology_search_read). The
        page images (~25 MB) aren't kept after it, as after a facesheet's read."""
        try:
            return self._pathology_search_read(pdf_path)
        finally:
            self._page_cache = None

    def _pathology_search_read(self, pdf_path):
        """Search text for one pathology report.

        A Patient ID, Chart ID, or MRN wins. Name and DOB are the fallback.
        """
        self._structured_chart_id = None
        first, last, dob = self.extract_name_dob_from_pdf(pdf_path)
        first, last = self._split_glued_initial(first), self._split_glued_surname(last)
        chart = getattr(self, "_structured_chart_id", None)
        if chart:
            if first and last and dob:
                self.log(
                    f"    Name on the report (not used for search): "
                    f"{last.title()}, {first.title()} {dob}"
                )
            return chart
        if first and last and dob:
            return f"{last.title()}, {first.title()} {dob}"
        return None

    def extract_name_dob_from_pdf(self, pdf_path):
        """Read the patient name and DOB in the Patient column.

        Also stores a chart / patient ID on self._structured_chart_id when
        the report has one. Physician lines and addresses are ignored.
        Returns (first, last, dob) or Nones — never a name from elsewhere.
        """
        self._structured_collected = None
        self._collected_ranked = []
        self._structured_chart_id = None
        self._structured_report_date = None
        self._ocr_pdf_path = pdf_path
        self._ocr_begin(pdf_path)
        try:
            lines = self._read_pdf_lines(pdf_path, max_pages=2, gray=True)
            def _usable(ls):
                return bool(ls) and bool(_chart_id_from_lines(ls)[0] or _name_dob_from_lines(ls)[0])
            if not _usable(lines):
                # Second look before anyone is asked: the same pages, despeckled.
                kept = self._ocr_text_state()
                again = self._read_pdf_lines(pdf_path, max_pages=2, gray=True, despeckle=True)
                if _usable(again):
                    self.log("    No patient ID or name + DOB on the first read; "
                             "found on a second, despeckled read")
                    lines = again
                else:
                    self._ocr_text_state(kept)    # the text shown and searched is what was used
            if not lines:
                return None, None, None
            chart, chart_ranked = _chart_id_from_lines(lines)
            self._structured_chart_id = chart
            self._note_ocr_candidates("Chart / Patient ID candidates", chart_ranked)
            picked, ranked = _name_dob_from_lines(lines)
            collected, coll_ranked = _date_from_lines(
                lines, _COLLECTED_LABEL_RE,
                avoid_res=(_DOB_LABEL_RE, _SIGNOUT_RE, _DOS_LABEL_RE, _NOT_CASE_DATE_RE),
            )
            if not collected and not coll_ranked:
                # No Collected label. Procedure Date is the case date. Not Sign-out.
                collected, coll_ranked = _date_from_lines(
                    lines, _DOS_LABEL_RE,
                    avoid_res=(_DOB_LABEL_RE, _SIGNOUT_RE, _NOT_CASE_DATE_RE),
                )
            if not collected:
                again = self._reread_collected_date(pdf_path)
                if again:
                    collected, how = again
                    coll_ranked = [{"value": collected, "score": 75,
                                    "where": f"second, sharper read ({how})"}]
                    self.log(f"    Collected date found on a second, sharper read: {collected}")
            self._structured_collected = collected
            self._collected_ranked = coll_ranked
            report_dates = []
            for cand in _date_from_lines(lines, _REPORT_DATE_RE,
                                         avoid_res=(_DOB_LABEL_RE, _COLLECTED_LABEL_RE, _DOS_LABEL_RE))[1]:
                report_dates.append(cand["value"])
            self._structured_report_date = self._latest_plausible_date(report_dates)
            pretty = []
            for cand in ranked:
                value = cand["value"]
                if isinstance(value, tuple) and len(value) == 3:
                    first, last, dob = value
                    shown = f"{last}, {first} {dob}"
                else:
                    shown = str(value)
                pretty.append({**cand, "value": shown})
            self._note_ocr_candidates("Name / DOB candidates", pretty)
            self._note_ocr_candidates("Date collected candidates", coll_ranked)
            if chart:
                where = next((c["where"] for c in chart_ranked if c["value"] == chart), "")
                self.log(f"    Chart / Patient ID {chart} taken from: {where}")
            if not picked:
                if not chart:
                    self.log("    No patient name + DOB sat next to a Patient label — not guessing.")
                if ranked:
                    self.log(
                        "    Rejected name candidates: "
                        + ", ".join(c["value"] for c in pretty[:4])
                    )
                for ln in lines[:8]:
                    shown = " ".join(w["text"] for w in ln.get("words") or [])
                    if shown.strip():
                        self.log("    OCR: " + shown[:110])
                return None, None, None
            first, last, dob = picked
            where = next((c["where"] for c in ranked if c["value"] == picked), "")
            self.log(f"    Name/DOB taken from: {where}")
            return first, last, dob
        except Exception as e:
            self.log(f"ERROR: OCR failed for {pdf_path}: {str(e)}")
            return None, None, None

    @staticmethod
    def _parse_mdy(text):
        from datetime import datetime as _dt
        try:
            return _dt.strptime((text or "").strip(), "%m/%d/%Y").date()
        except ValueError:
            return None

    def _latest_plausible_date(self, dates):
        """Latest MM/DD/YYYY in `dates` between 2020 and tomorrow, as a string."""
        from datetime import date as _date, timedelta
        ok = [d for d in (self._parse_mdy(x) for x in dates or [])
              if d and d.year >= 2020 and d <= _date.today() + timedelta(days=1)]
        return max(ok).strftime("%m/%d/%Y") if ok else None

    def _reread_collected_date(self, pdf_path):
        """Second, sharper OCR of the report header for the collected / procedure
        date, used only when the normal read found none. Returns (date, how) or None."""
        from PIL import ImageOps, ImageEnhance, ImageFilter
        from datetime import date as _date
        try:
            images = self._pdf_pages(pdf_path, gray=True, first_page=1, last_page=1, dpi=400)
        except Exception:
            return None
        if not images:
            return None
        img = images[0]
        width, height = img.size
        gray = ImageOps.autocontrast(img.crop((0, 0, width, int(height * 0.45))).convert("L"))
        variants = [
            ("sharpened", ImageEnhance.Contrast(gray).enhance(2.0).filter(ImageFilter.SHARPEN), 6),
            ("black and white", gray.point(lambda v: 255 if v > 150 else 0), 6),
            ("loose layout", gray, 11),
        ]
        for how, image, psm in variants:
            try:
                lines = self._tesseract_lines(image, psm=psm)
            except Exception:
                continue
            for label_re, avoid in (
                (_COLLECTED_LABEL_RE, (_DOB_LABEL_RE, _SIGNOUT_RE, _DOS_LABEL_RE, _NOT_CASE_DATE_RE)),
                (_DOS_LABEL_RE, (_DOB_LABEL_RE, _SIGNOUT_RE, _NOT_CASE_DATE_RE)),
            ):
                found, _ranked = _date_from_lines(lines, label_re, avoid_res=avoid)
                when = self._parse_mdy(found)
                if when and 2020 <= when.year and when <= _date.today():
                    return found, how
        return None
