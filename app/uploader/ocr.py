"""Reading scanned PDFs: Tesseract, the column reader, dates, OCR debug and the replay recording."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)


class OcrMixin:
    
    def extract_mrn_from_pdf(self, pdf_path):
        """Read the MRN that sits next to an MRN label. Returns None rather than a guess."""
        self._structured_dos = None
        self._dos_ranked = []
        self._ocr_pdf_path = pdf_path
        self._ocr_begin(pdf_path)
        try:
            lines = self._read_pdf_lines(pdf_path, max_pages=1)
            if not lines:
                return None
            mrn, ranked = _mrn_from_lines(lines)
            dos, dos_ranked = _date_from_lines(
                lines, _DOS_LABEL_RE, avoid_res=(_DOB_LABEL_RE, _COLLECTED_LABEL_RE)
            )
            self._structured_dos = dos
            self._dos_ranked = dos_ranked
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
            self.log(f"ERROR: OCR failed for {pdf_path}: {str(e)}")
            return None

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
            replay["misses"] += 1
            return []
        lines = self._tesseract_read(image, psm)
        tape = getattr(self, "_ocr_tape", None)
        if tape is not None:
            tape["ocr"].append({"psm": psm, "size": list(image.size), "lines": lines})
        return lines

    def _pdf_pages(self, pdf_path, **kw):
        """pdf2image pages. Recorded (sizes only) for the OCR replay set; a replay
        gets blank pages of the same sizes, so every crop comes out the same."""
        replay = getattr(self, "_ocr_replay", None)
        if replay is not None:
            from PIL import Image
            for rec in replay["pages"]:
                if not rec.get("_used") and rec["kw"] == kw:
                    rec["_used"] = True
                    return [Image.new("RGB", tuple(size), "white") for size in rec["sizes"]]
            replay["misses"] += 1
            return []
        images = pdf2image.convert_from_path(pdf_path, **kw)
        tape = getattr(self, "_ocr_tape", None)
        if tape is not None:
            tape["pages"].append({"kw": kw, "sizes": [list(i.size) for i in images]})
        return images

    def _ocr_begin(self, pdf_path):
        """Start recording the OCR of one file (not during a replay)."""
        if getattr(self, "_ocr_replay", None) is not None:
            return
        self._ocr_tape = {"pages": [], "ocr": []}
        if not hasattr(self, "_ocr_tapes"):
            self._ocr_tapes, self._ocr_reads = {}, {}
        self._ocr_tapes[pdf_path] = self._ocr_tape

    def _note_ocr_read(self, pdf_path, result, date):
        """What the OCR read for this file, before any correction."""
        if not hasattr(self, "_ocr_reads"):
            self._ocr_reads = {}
        self._ocr_reads[pdf_path] = {"result": result, "date": date}

    def _replay_dir(self):
        return os.path.join(self._data_dir, "ocr_replay")

    def _save_replay(self, pdf_path, worked, worked_date):
        """After a successful upload: keep this file's recorded OCR with what the
        OCR read and what actually found the patient. Local only (git-ignored),
        newest 500 kept. Never raises."""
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
                "mode": self.mode.get(),
                "file": os.path.basename(pdf_path),
                "saved": time.strftime("%Y-%m-%d %H:%M"),
                "read": read.get("result"),
                "read_date": read.get("date"),
                "worked": worked,
                "worked_date": worked_date,
                "corrected": bool(worked) and (read.get("result") or "") != worked,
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
        w, h = gray.size
        small = gray.resize((max(1, w // 3), max(1, h // 3)))
        sw, sh = small.size
        sp = small.load()
        horiz = []
        for y in range(sh):
            dark = sum(1 for x in range(sw) if sp[x, y] < 100)
            horiz.append(dark > sw * 0.62)
        vert = []
        for x in range(sw):
            run = best = 0
            for y in range(sh):
                if sp[x, y] < 100:
                    run += 1
                    best = max(best, run)
                else:
                    run = 0
            vert.append(best > sh * 0.07)
        px = gray.load()
        for y, hit in enumerate(horiz):
            if not hit:
                continue
            y0 = int(y * h / sh)
            y1 = min(h, int((y + 1) * h / sh) + 2)
            for yy in range(y0, y1):
                for x in range(w):
                    if px[x, yy] < 190:
                        px[x, yy] = 255
        for x, hit in enumerate(vert):
            if not hit:
                continue
            x0 = int(x * w / sw)
            x1 = min(w, int((x + 1) * w / sw) + 2)
            for xx in range(x0, x1):
                for y in range(h):
                    if px[xx, y] < 180:
                        px[xx, y] = 255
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

    def _read_pdf_lines(self, pdf_path, max_pages):
        """OCR a PDF into lines. Contrast-boosted, with a sparse-page fallback."""
        from PIL import ImageOps, ImageEnhance, ImageFilter
        pytesseract.pytesseract.tesseract_cmd = self.tesseract_entry.get()
        images = self._pdf_pages(pdf_path, first_page=1, last_page=max_pages, dpi=300)
        if not images:
            self._last_ocr_text = ""
            self._last_ocr_text_raw = ""
            return []
        all_lines = []
        raw_pages = []
        for img in images:
            gray = ImageOps.autocontrast(img.convert("L"))
            gray = ImageEnhance.Contrast(gray).enhance(2.0).filter(ImageFilter.SHARPEN)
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
                self.log("    Reading the patient box one column at a time")
                col_lines = self._read_header_columns(gray)
                col_blob = "\n".join(ln.get("text") or "" for ln in col_lines)
                named = any(
                    _parse_patient_words(_patient_name_slice(ln.get("text") or "") or "")
                    for ln in col_lines
                    if _find_patient_label(ln.get("text") or "")
                )
                if _DOB_LABEL_RE.search(col_blob) or _CHART_LABEL_RE.search(col_blob) or named:
                    lines = col_lines + lines
                else:
                    for ln in col_lines[:6]:
                        shown = (ln.get("text") or "").strip()
                        if shown:
                            self.log("    Column: " + shown[:110])
            raw_pages.append("\n".join(ln["text"] for ln in lines))
            all_lines.extend(lines)
        self._ocr_pdf_path = pdf_path
        self._last_ocr_text_raw = "\n\n--- Page Break ---\n\n".join(raw_pages)
        self._last_ocr_text = " ".join(page.replace("\n", " ") for page in raw_pages)
        return all_lines

    def _note_ocr_candidates(self, title, ranked):
        if not ranked:
            return
        rows = [f"--- {title} ---"]
        for cand in ranked[:6]:
            rows.append(f"  {cand['value']}  (score {cand['score']})  near: {cand.get('where', '')}")
        self._last_ocr_text_raw = (self._last_ocr_text_raw or "") + "\n\n" + "\n".join(rows)

    def _record_ocr_debug(self, filename, result, when=None):
        """Keep a shareable block for this file: the decision, the header, and the candidates."""
        raw = self._last_ocr_text_raw or ""
        head, sep, notes = raw.partition("\n\n--- ")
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
        block = [
            f"======== {filename} ========",
            f"result: {result or 'FAILED'}",
            f"chart: {getattr(self, '_structured_chart_id', None) or ''}",
            f"collected: {when or ''}",
            "--- ocr ---",
            *kept,
        ]
        if sep:
            block.append("--- " + notes)
        self._ocr_debug.append("\n".join(block))

    def _ocr_debug_path(self):
        """In app/data/, not in the scanned-files folder."""
        return os.path.join(self._data_dir, "ocr_debug.txt")

    def _write_ocr_debug(self):
        """Write data/ocr_debug.txt. This is the file to attach."""
        if not self._ocr_debug:
            return None
        path = self._ocr_debug_path()
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n\n".join(self._ocr_debug))
                fh.write("\n")
            return path
        except OSError as exc:
            self.log(f"Could not write OCR debug: {exc}")
            return None

    def _copy_ocr_debug(self):
        """Copy the last scan's OCR debug to the clipboard."""
        text = "\n\n".join(self._ocr_debug)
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
        self.log("OCR debug copied. Paste it into the chat with the filename that was wrong.")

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

    def _pathology_search_from_pdf(self, pdf_path):
        """Search text for one pathology report.

        A Patient ID, Chart ID, or MRN wins. Name and DOB are the fallback.
        """
        self._structured_chart_id = None
        first, last, dob = self.extract_name_dob_from_pdf(pdf_path)
        first = self._split_glued_initial(first)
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
            lines = self._read_pdf_lines(pdf_path, max_pages=2)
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
            report_dates, _r = [], None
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
            images = self._pdf_pages(pdf_path, first_page=1, last_page=1, dpi=400)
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
