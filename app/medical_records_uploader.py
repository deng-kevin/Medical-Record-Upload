# ── Startup safety net ──────────────────────────────────────────────────────
# Started with pythonw there is no console, so an error while starting (for
# example a missing package) used to mean nothing appeared at all. This runs
# before every other import: any error that would end the program is written
# to data/logs/startup_error.txt and shown in a Windows message box.
import sys as _sys


def _report_fatal_error(exc_type, exc, tb):
    import os as _os, time as _time, traceback as _tb
    text = "".join(_tb.format_exception(exc_type, exc, tb))
    folder = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data", "logs")
    path = _os.path.join(folder, "startup_error.txt")
    try:
        _os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"{_time.strftime('%Y-%m-%d %H:%M:%S')}  Python {_sys.version.split()[0]}"
                     f"  ({_sys.executable})\n\n{text}")
    except OSError:
        path = "(could not be saved)"
    if _os.environ.get("MRU_NO_ERROR_DIALOG"):      # automated tests only
        return
    hint = ""
    if issubclass(exc_type, ImportError):
        hint = ("\n\nA Python package is missing for this Python. Run Setup\\setup.bat, "
                "or check that the shortcut points to the Python the packages were installed in.")
    message = (f"The Medical Records Uploader could not start.\n\n"
               f"{exc_type.__name__}: {exc}{hint}\n\nDetails were saved to:\n{path}")
    try:
        import ctypes as _ct
        _ct.windll.user32.MessageBoxW(0, message, "Medical Records Uploader", 0x10)
    except Exception:
        pass


_sys.excepthook = _report_fatal_error
# ────────────────────────────────────────────────────────────────────────────

import os
import time
import re
import json
import traceback
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext, messagebox, simpledialog
import tkinter.font as tkfont
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, StaleElementReferenceException
from selenium.webdriver.common.keys import Keys
import pytesseract
import pdf2image
import threading
import queue
import ctypes
from ctypes import wintypes
try:
    import winsound
except ImportError:          # not on Windows
    winsound = None

# Suppress the brief console flash that appears on Windows when pytesseract
# and pdf2image (poppler) spawn child processes.
if os.name == 'nt':
    _orig_popen_init = subprocess.Popen.__init__
    def _popen_no_window(self, *args, **kwargs):
        if 'creationflags' not in kwargs:
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
        _orig_popen_init(self, *args, **kwargs)
    subprocess.Popen.__init__ = _popen_no_window

# Dedicated Chrome profile that keeps the SIS login. Built from the Windows
# user folder so it works on any login without editing the script.
CHROME_PROFILE_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local"),
    "Google", "Chrome", "SeleniumProfile",
)

# --- OCR FIELD READERS (pure) ---
# Read a value that sits next to its own label. Never take the first
# number/name/date on the page — that is what was filing the wrong patient.

_DIGIT_FIX = str.maketrans({
    "O": "0", "o": "0", "Q": "0", "D": "0",
    "I": "1", "l": "1", "|": "1",
    "S": "5", "s": "5",
    "B": "8",
    "Z": "2", "z": "2",
    "G": "6",
})

_MRN_LABEL_RE = re.compile(
    r"(?<!\w)(?:MRN|M\.R\.N\.?|MR\s*#|Medical\s+Record(?:\s+(?:Number|No\.?|#))?)(?!\w)",
    re.IGNORECASE,
)
_MRN_REJECT_RE = re.compile(
    r"\b(?:phone|fax|zip|postal|group|policy|member|subscriber|account|claim|"
    r"auth(?:orization)?|npi|ssn|social|cpt|icd|extension|guarantor|acct)\b",
    re.IGNORECASE,
)
_DOS_LABEL_RE = re.compile(
    r"\b(?:Date\s+of\s+Service|Procedure\s+Date|Service\s+Date|DOS)\b"
    # "Date Procedure: of Service" when a word landed in the middle.
    r"|\bDate\s+\S{1,20}\s+of\s+Service\b"
    # "Date of 11/02/2026" when the word Service was on the line above.
    r"|\bDate\s+of(?!\s+Birth)\b",
    re.IGNORECASE,
)
_DOB_LABEL_RE = re.compile(
    r"\b(?:DOB|D\.O\.B\.?|Date\s+of\s+Birth|Birth(?:\s+\S+){0,2}\s*Date|Born)\b"
    # "'t Date", "`t Date", "ai Date" when Birth was not read. Not "Sign-out Date".
    r"|(?<!Sign-)(?<!Sign\s)(?:^|[\s:])[^A-Za-z\s]{0,3}[A-Za-z]{1,3}\s+Date\b"
    # "Date: 03/09/1961" when Birth was not read. A 19xx year is not the case date.
    r"|(?:^|[\s:])Date(?=\s*:?\s*\d{1,2}[/\-\.]\d{1,2}[/\-\.]19\d{2})",
    re.IGNORECASE,
)
_COLLECTED_LABEL_RE = re.compile(
    r"\b(?:Date\s+Collected|Collection\s+Date|Specimen\s+Date|Collected\s+Date)\b"
    r"|\bCollected\s*:",
    re.IGNORECASE,
)
# These dates sit near the case date. They are not the case date.
_NOT_CASE_DATE_RE = re.compile(
    r"\b(?:Received|Reported|Printed|Signed|Release|Sign[\s-]*out)\b",
    re.IGNORECASE,
)
_NOT_PATIENT_RE = re.compile(
    r"\b(?:Physician|Provider|Doctor|Ordering|Referring|Pathologist|Surgeon|Attending)\b",
    re.IGNORECASE,
)
_PATIENT_LABEL_RE = re.compile(
    r"\b(?:Pat[i1l][ea]?\s*nt\s+Name|Pat[i1l][ea]?\s*nt\s+Information|Pt\.?\s*Name|"
    r"Pat[i1l][ea]?\s*nt(?!\s*(?:ID|#|No\.?|Number)))\b\s*:?\s*",
    re.IGNORECASE,
)
# The value after "Patient" ends at the next field. Otherwise the physician
# or "Lake View, CA 90000" gets read as the patient.
_PATIENT_VALUE_STOP_RE = re.compile(
    r"\b(?:Gender|Sex|Birth\s*Date|D\.?O\.?B\.?|Date\s+of\s+Birth|Born|"
    r"Referring|Physician|Doctor|Provider|Pathologist|"
    r"Accession(?:ing)?|Accessing|Case\s*(?:Number|No\.?|#)|"
    r"Procedure\s+Date|Service\s+Date|Date\s+of\s+Service|"
    r"Sign[\s-]*out|Date\s+Collected|Collection\s+Date|Collected|Received|Reported|"
    r"Age|MRN|Chart|Phone|Fax|Tel|SSN|Fasting|AKA|Patient\s*ID|"
    r"Diagnosis|Identifiers?|Clinical|History|Specimen|Gross|Microscopic|Lab)\b",
    re.IGNORECASE,
)
# Patient's own number. Client #, Sample ID, and Case # are not this.
_CHART_LABEL_RE = re.compile(
    r"(?<!\w)(?:MRN|M\.R\.N\.?|MR\s*#|Medical\s+Record(?:\s+(?:Number|No\.?|#))?|"
    r"Med\s*Rec(?:\s*(?:Number|No\.?|#))?|"
    r"Patient\s*i?\s*(?:ID|#|No\.?|Number)|Chart\s*(?:ID|#|No\.?|Number)|Pt\.?\s*(?:ID|#)|"
    r"Acct\.?\s*(?:#|No\.?|Number)?|Account\s*(?:#|No\.?|Number))(?!\w)",
    re.IGNORECASE,
)
_CHART_REJECT_RE = re.compile(
    r"\b(?:phone|fax|zip|postal|group|policy|member|subscriber|account|claim|"
    r"auth(?:orization)?|npi|ssn|social|cpt|icd|extension|guarantor|acct|"
    r"client|sample|specimen|requisition|accession|dept|clia|case)\b",
    re.IGNORECASE,
)
_ID_STOP_RE = re.compile(
    r"\b(?:Phone|Fax|DOB|D\.?O\.?B\.?|Birth|Gender|Age|Collected|Received|Reported|"
    r"Specimen|Requisition|Client|Sample|Case|Referring|Physician)\b"
    r"|\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}"
    r"|\b[A-Za-z]{2}\s+\d{5}(?:-\d{4})?\b",
    re.IGNORECASE,
)
_SIGNOUT_RE = re.compile(r"\bSign[\s-]*out(?:\s+Date)?\b", re.IGNORECASE)
# When the lab reported the result. Used ONLY as a "case can't be after this"
# limit when no collected date is readable — never to choose the case.
_REPORT_DATE_RE = re.compile(r"\b(?:Reported|Sign[\s-]*out(?:\s+Date)?)\b\s*:?", re.IGNORECASE)
_ADDRESS_RE = re.compile(
    r"\b(?:Ave\.?|Avenue|Street|Blvd\.?|Boulevard|Road|Suite|P\.?O\.?\s*Box)\b"
    r"|\b[A-Za-z]{2}\s+\d{5}(?:-\d{4})?\b"
    r"|\b\d{5}(?:-\d{4})?\b",
    re.IGNORECASE,
)
# Where a street or city/state begins, so it is not part of the name.
_ADDRESS_START_RE = re.compile(
    r"\b\d{2,6}\s+[A-Za-z]"
    r"|\b(?:Ave\.?|Avenue|Street|St\.?|Blvd\.?|Boulevard|Road|Rd\.?|Suite|Ste\.?|"
    r"Drive|Dr\.?|Lane|Ln\.?|Way|Court|Ct\.?|P\.?O\.?\s*Box)\b"
    r"|\b[A-Za-z]{2}\s+\d{5}(?:-\d{4})?\b",
    re.IGNORECASE,
)
_COLUMN_HEADER_RE = re.compile(
    r"^(?:Specimen|Client|Sample|Insurance|Guarantor|Billing|Physician|Referring|"
    r"Ordering|Pathologist|Provider)$",
    re.IGNORECASE,
)
_NOT_NAME_WORD = {
    "information", "specimen", "client", "patient", "physician", "doctor",
    "referring", "pathologist", "laboratory", "laboratories", "report", "status",
    "sample", "male", "female", "gender", "quest", "diagnostics", "collected",
    "received", "reported", "phone", "chart", "fasting", "dob", "pathology",
    "colon", "director", "medical", "accessing", "accession", "clinical",
    "comment", "gross", "microscopic", "diagnosis", "polyp", "biopsy",
    "description", "electronic", "page", "histology", "procedure", "birth",
    "date", "sex", "case", "number", "sign", "out",
    "identifiers", "identifier", "stomach", "gastric", "body", "biopsy",
    "antrum", "duodenum", "esophagus", "location", "history", "clinical",
    "the", "and", "for", "with", "from", "of", "in", "on", "by",
    "results", "result", "lab", "labs",
    "examination", "exam", "performed", "perform", "description",
    "consists", "consist", "consisting", "multiple", "fragment", "fragments",
    "formalin", "labeled", "label", "gray", "grey", "tissue",
    "chronic", "gastritis", "minimal", "appropriate", "controls", "control",
    "metaplasia", "helicobacter", "dysplasia", "mucosa", "identified", "stain",
    "significant", "lesion", "egd",
    "colonic", "without", "inflammation", "submitted", "entirely",
    "as", "mucosal", "mass",
    "margin", "double", "suture", "lateral", "surface", "polypoid",
    "gallbladder", "reveals", "glistening", "smooth", "opening",
    "measuring", "cassette", "aggregate", "received",
    "two", "all", "one", "cm", "mm", "jall", "gener",
}
_STATE_ABBR = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "IA", "ID", "IL", "IN",
    "KS", "KY", "LA", "MA", "MD", "ME", "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH",
    "NJ", "NM", "NV", "NY", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VA",
    "VT", "WA", "WI", "WV", "WY", "DC",
}
_NAME_WORD = r"[A-Za-z][A-Za-z'\-\.]*"
_NAME_ONLY_RE = re.compile(r"\bName\b\s*:?\s*", re.IGNORECASE)
_BAD_NAME_PREFIX_RE = re.compile(
    r"\b(?:Physician|Doctor|Provider|Pathologist|Client|Surgeon|Ordering|Referring|Technician|Tech)\s*$",
    re.IGNORECASE,
)
# A line that is a field, not the patient's name. Keep looking past these.
_SKIP_NAME_LINE_RE = re.compile(
    r"^(?:DOB|D\.?O\.?B\.?|Gender|Sex|Age|Phone|Fax|Fasting|MRN|Chart|Birth|Date|SSN|Acct|Account)\b",
    re.IGNORECASE,
)


def _is_printed_state(side):
    """'Lake View, CA' has the state in capitals. 'Wa' and 'La' are surnames."""
    parts = (side or "").split()
    if len(parts) != 1:
        return False
    bare = re.sub(r"[^A-Za-z]", "", parts[0])
    return len(bare) == 2 and bare.isupper() and bare in _STATE_ABBR


def _find_patient_label(text):
    """Patient / Patient Name / Patient Information, or a bare Name: that is not the physician."""
    match = _PATIENT_LABEL_RE.search(text or "")
    if match:
        return match
    match = _NAME_ONLY_RE.search(text or "")
    if match and not _BAD_NAME_PREFIX_RE.search((text or "")[:match.start()]):
        return match
    return None


def _line_text_and_spans(line):
    parts = []
    spans = []
    cursor = 0
    for i, word in enumerate(line.get("words") or []):
        if i:
            cursor += 1
        start = cursor
        parts.append(word["text"])
        cursor += len(word["text"])
        spans.append((start, cursor, word))
    if parts:
        return " ".join(parts), spans
    return line.get("text") or "", []


def _best_unique(cands, min_score, margin):
    """Pick the highest-scoring distinct value, or None if it is a coin flip."""
    if not cands:
        return None, []
    best_by_value = {}
    for cand in cands:
        prev = best_by_value.get(cand["value"])
        if prev is None or cand["score"] > prev["score"]:
            best_by_value[cand["value"]] = cand
    ranked = sorted(best_by_value.values(), key=lambda c: c["score"], reverse=True)
    if ranked[0]["score"] < min_score:
        return None, ranked
    if len(ranked) > 1 and ranked[0]["score"] - ranked[1]["score"] < margin:
        return None, ranked
    return ranked[0]["value"], ranked


def _digit_runs(text):
    runs = []
    for match in re.finditer(r"[0-9OoQDIl|!SsBZzG]{4,8}", text or ""):
        raw = match.group(0)
        if not re.search(r"\d", raw):
            continue
        fixed = re.sub(r"\D", "", raw.translate(_DIGIT_FIX))
        if 4 <= len(fixed) <= 7 and fixed not in runs:
            runs.append(fixed)
    return runs


def _format_date_parts(month, day, year):
    try:
        month, day, year = int(month), int(day), int(year)
    except (TypeError, ValueError):
        return None
    if year < 100:
        year += 2000 if year <= 30 else 1900
    if not (1 <= month <= 12 and 1 <= day <= 31 and 1900 <= year <= 2100):
        return None
    return f"{month:02d}/{day:02d}/{year}"


def _dates_in_text(text):
    if not text:
        return []
    # "12/01/198" + "7" when the last digit of the year falls on the next word.
    text = re.sub(
        r"(\d{1,2}[/\-\.]\d{1,2}[/\-\.])(\d{3})\s+(\d)\b",
        lambda m: m.group(1) + m.group(2) + m.group(3)
        if 190 <= int(m.group(2)) <= 209 else m.group(0),
        text,
    )
    # "10/1 4/2026" when a space landed inside the day.
    text = re.sub(r"(\d{1,2}[/\-\.])(\d)\s+(\d)([/\-\.]\d{4})\b", r"\1\2\3\4", text)

    def fix_chunk(match):
        raw = match.group(0)
        if not re.search(r"\d", raw):
            return raw
        return raw.translate(_DIGIT_FIX)

    cooked = re.sub(r"[0-9OoQDIl|!SsBZzG/\-\.]{4,}", fix_chunk, text)
    found = []
    masked = list(cooked)
    for match in re.finditer(r"(\d{4})[/\-\.](\d{1,2})[/\-\.](\d{1,2})", cooked):
        date = _format_date_parts(match.group(2), match.group(3), match.group(1))
        if date and date not in found:
            found.append(date)
        for i in range(match.start(), match.end()):
            masked[i] = " "
    for match in re.finditer(r"(\d{1,2})[/\-\.](\d{1,2})[/\-\.](\d{2,4})", "".join(masked)):
        date = _format_date_parts(match.group(1), match.group(2), match.group(3))
        if date and date not in found:
            found.append(date)
        for i in range(match.start(), match.end()):
            masked[i] = " "
    # "1128/1969" when the slash between the month and the day was not read.
    for match in re.finditer(r"(?<!\d)(\d{2})(\d{2})/(\d{4})(?!\d)", "".join(masked)):
        date = _format_date_parts(match.group(1), match.group(2), match.group(3))
        if date and date not in found:
            found.append(date)
    return found


def _mrn_from_lines(lines, label_re=None, reject_re=None, stop_re=None, prefix_mode="any"):
    label_re = label_re or _MRN_LABEL_RE
    reject_re = reject_re or _MRN_REJECT_RE
    cands = []
    for i, line in enumerate(lines):
        text, _spans = _line_text_and_spans(line)
        match = label_re.search(text)
        if not match:
            continue
        before = text[:match.start()]
        if prefix_mode == "glued":
            # "Sample ID" / "Client #" is not a patient id. A client number
            # earlier on the same row is a different column, so it does not count.
            if re.search(
                r"\b(?:client|sample|specimen|requisition|phone|fax|zip|case|account|acct)\b[\s:#.\-]*$",
                before,
                re.IGNORECASE,
            ):
                continue
        elif reject_re.search(before):
            continue
        # "Ext MRN:" is a blank extra field. The chart number is the other MRN.
        if re.search(r"\bExt(?:ernal)?\s*$", before, re.IGNORECASE):
            continue
        after = text[match.end():]
        if stop_re:
            stop = stop_re.search(after)
            if stop:
                after = after[:stop.start()]
        regions = [(after, 0, text)]
        if i + 1 < len(lines):
            nxt, _ = _line_text_and_spans(lines[i + 1])
            if nxt and not label_re.search(nxt) and not reject_re.search(nxt):
                if stop_re:
                    stop = stop_re.search(nxt)
                    if stop:
                        nxt = nxt[:stop.start()]
                if nxt.strip():
                    regions.append((nxt, 1, nxt))
        for blob, dist, where in regions:
            if dist > 0 and reject_re.search(blob):
                continue
            # A street number on the next line is not the MRN.
            if re.search(
                r"\b(?:address|ave\.?|avenue|street|st\.?|blvd\.?|boulevard|rd\.?|road|way|apt|drive|lane)\b",
                blob,
                re.IGNORECASE,
            ):
                continue
            for run in _digit_runs(blob):
                score = 70 - dist * 25
                if len(run) == 5:
                    score += 25
                elif len(run) != 6:
                    score -= 15
                label = text[match.start():match.end()]
                if re.search(r"MRN|M\.R\.N|Medical\s+Record|Med\s*Rec", label, re.I):
                    score += 20
                if prefix_mode != "glued" and reject_re.search(where):
                    score -= 50
                cands.append({"value": run, "score": score, "where": where[:90]})
    return _best_unique(cands, min_score=55, margin=12)


def _bare_header_id(lines):
    """A Patient ID whose label was split off, leaving a lone 5-digit number.

    Quest sometimes reads 'Patient ID: 86012' as '86012' on the phone line
    and the word Patient on the next line. A ZIP such as 91801-5860 is not this.
    """
    header = []
    for line in lines:
        text, _spans = _line_text_and_spans(line)
        if re.search(r"\b(?:DIAGNOSIS|GROSS|TISSUE|MICROSCOPIC|CLINICAL)\b", text, re.I):
            break
        header.append(text)
    cands = []
    for i, text in enumerate(header):
        masked = re.sub(r"\b\d{5}-\d{4}\b", " ", text)
        masked = re.sub(r"\d{6,}-\d{4,6}", " ", masked)
        masked = re.sub(
            r"\b(?:" + "|".join(sorted(_STATE_ABBR)) + r")\s+\d{5}\b",
            " ",
            masked,
        )
        window = " ".join(header[max(0, i - 1): i + 2])
        near_patient = bool(
            re.search(r"\bPatient\b", window, re.I)
            or any(_is_patientish(tok) for tok in re.split(r"\s+", window))
        )
        for match in re.finditer(r"(?<!\d)(\d{5})(?!\d)", masked):
            if not near_patient and not re.search(r"\b(?:ID|MRN|Phone)\b", text, re.I):
                continue
            score = 80 if near_patient else 60
            cands.append({"value": match.group(1), "score": score, "where": text[:90]})
    return _best_unique(cands, min_score=70, margin=12)


def _chart_id_from_lines(lines):
    """MRN, Patient ID, or Chart ID. Not Client #, Sample ID, or Case #."""
    value, ranked = _mrn_from_lines(
        lines, _CHART_LABEL_RE, _CHART_REJECT_RE, _ID_STOP_RE, prefix_mode="glued"
    )
    if value:
        return value, ranked
    # "Patent: 70412" when Patient ID lost the word ID.
    loose = []
    for line in lines:
        text, _spans = _line_text_and_spans(line)
        if re.search(r"\b(?:DIAGNOSIS|GROSS|TISSUE|MICROSCOPIC)\b", text, re.I):
            break
        for match in re.finditer(r"\b([A-Za-z]{4,8})\s*:\s*(\d{5})\b", text):
            if not _is_patientish(match.group(1)):
                continue
            loose.append({"value": match.group(2), "score": 90, "where": text[:90]})
    if loose:
        picked, loose_ranked = _best_unique(loose, min_score=70, margin=12)
        return picked, ranked + loose_ranked
    bare, bare_ranked = _bare_header_id(lines)
    return bare, ranked + bare_ranked


def _stitch_split_year(text, nxt):
    """'12/17/196' at the end of a line and '6' at the start of the next."""
    match = re.search(r"(\d{1,2}[/\-\.]\d{1,2}[/\-\.])(\d{3})\s*$", text or "")
    if not match or not nxt:
        return text
    if not 190 <= int(match.group(2)) <= 209:
        return text
    lead = re.match(r"\s*(\d)\b", nxt)
    if not lead:
        return text
    return text + lead.group(1)


def _date_from_lines(lines, label_re, avoid_res=()):
    cands = []
    for i, line in enumerate(lines):
        text, _spans = _line_text_and_spans(line)
        nxt = ""
        if i + 1 < len(lines):
            nxt, _ = _line_text_and_spans(lines[i + 1])
        text = _stitch_split_year(text, nxt)
        match = label_re.search(text)
        include_label = False
        # "of Service" on one line and "Date 11/10/2026" on the next.
        if not match and label_re is _DOS_LABEL_RE:
            bare = re.search(r"\bDate\s+\d{1,2}[/\-\.]\d{1,2}[/\-\.]20\d{2}", text)
            if bare and i:
                nearby = []
                for back in (1, 2):
                    if i - back >= 0:
                        earlier, _ = _line_text_and_spans(lines[i - back])
                        nearby.append(earlier)
                if re.search(r"\bService\b", " ".join(nearby), re.IGNORECASE):
                    match = bare
                    include_label = True
        if not match:
            continue
        after = text[match.start() if include_label else match.end():]
        for rx in avoid_res:
            stop = rx.search(after)
            if stop:
                after = after[:stop.start()]
        blobs = [(after, 0, text)]
        if not _dates_in_text(after) and nxt:
            if nxt and not any(rx.search(nxt) for rx in avoid_res) and not label_re.search(nxt):
                blobs.append((nxt, 1, nxt))
        for blob, dist, where in blobs:
            dates = _dates_in_text(blob)
            if not dates:
                # "Procedure Date: 11/06" and the year on "11/06/2026" elsewhere.
                partial = re.search(r"\b(\d{1,2})[/\-\.](\d{1,2})(?!\s*[/\-\.]\d)", blob)
                if partial:
                    md = f"{int(partial.group(1)):02d}/{int(partial.group(2)):02d}"
                    for other in lines:
                        other_text, _ = _line_text_and_spans(other)
                        for date in _dates_in_text(other_text):
                            if date[:5] == md and (_date_year(date) or 0) >= 2020:
                                dates = [date]
                                break
                        if dates:
                            break
            if not dates:
                continue
            # Sign-out mashed onto the procedure line can put its date first.
            # The procedure date is the earlier of the two.
            if len(dates) > 1 and _SIGNOUT_RE.search(where):
                dates = [min(dates, key=lambda d: (int(d[6:]), int(d[:2]), int(d[3:5])))]
            cands.append({
                "value": dates[0],
                "score": 75 - dist * 20 - (20 if re.search(r"\b\d{5}(?:-\d{4})?\b", where) else 0),
                "where": where[:90],
            })
    # "11/25/2!" is not 2021. A year that is not printed must not cancel
    # the same month and day printed in full.
    printed = {}
    for cand in cands:
        if cand["value"][-4:] in cand["where"]:
            printed.setdefault(cand["value"][:5], set()).add(cand["value"])
    if printed:
        cands = [
            cand for cand in cands
            if cand["value"][:5] not in printed or cand["value"] in printed[cand["value"][:5]]
        ]
    return _best_unique(cands, min_score=55, margin=10)


_PINYIN = frozenset("""
a ai an ang ao ba bai ban bang bao bei ben beng bi bian biao bie bin bing bo bu
pa pai pan pang pao pei pen peng pi pian piao pie pin ping po pu
ma mai man mang mao me mei men meng mi mian miao mie min ming mo mu
fa fan fang fei fen feng fo fu
da dai dan dang dao de dei den deng di dia dian diao die ding diu dong dou du duan dui dun duo
ta tai tan tang tao te teng ti tian tiao tie ting tong tou tu tuan tui tun tuo
na nai nan nang nao ne nei nen neng ni nian niang niao nie nin ning niu nong nou nu nuan nuo nv nve
la lai lan lang lao le lei leng li lia lian liang liao lie lin ling liu long lou lu luan lun luo lv lve
ga gai gan gang gao ge gei gen geng gong gou gu gua guai guan guang gui gun guo
ka kai kan kang kao ke ken keng kong kou ku kua kuai kuan kuang kui kun kuo
ha hai han hang hao he hei hen heng hong hou hu hua huai huan huang hui hun huo
ji jia jian jiang jiao jie jin jing jiong jiu ju juan jue jun
qi qia qian qiang qiao qie qin qing qiong qiu qu quan que qun
xi xia xian xiang xiao xie xin xing xiong xiu xu xuan xue xun
zha zhai zhan zhang zhao zhe zhei zhen zheng zhi zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo
cha chai chan chang chao che chen cheng chi chong chou chu chua chuai chuan chuang chui chun chuo
sha shai shan shang shao she shei shen sheng shi shou shu shua shuai shuan shuang shui shun shuo
re ren reng ri rong rou ru ruan rui run ruo
za zai zan zang zao ze zei zen zeng zi zong zou zu zuan zui zun zuo
ca cai can cang cao ce cen ceng ci cong cou cu cuan cui cun cuo
sa sai san sang sao se sen seng si song sou su suan sui sun suo
ya yan yang yao ye yi yin ying yo yong you yu yuan yue yun
wa wai wan wang wei wen weng wo wu er
""".split())
_PINYIN_LONG = tuple(sorted(_PINYIN, key=len, reverse=True))


def _is_pinyin_name(token):
    s = re.sub(r"[^a-z]", "", (token or "").lower())
    i = 0
    while i < len(s):
        hit = next((syl for syl in _PINYIN_LONG if s.startswith(syl, i)), None)
        if not hit:
            return False
        i += len(hit)
    return bool(s)


def _repair_pinyin_given(first):
    """Tesseract reads q as g: Junqing comes back as Junging."""
    swaps = (
        ("giong", "qiong"),
        ("giang", "qiang"),
        ("ging", "qing"),
        ("giao", "qiao"),
        ("gian", "qian"),
        ("giu", "qiu"),
        ("gin", "qin"),
    )
    fixed = []
    for word in (first or "").split():
        bare = re.sub(r"[^A-Za-z]", "", word)
        low = bare.lower()
        trial = low
        if len(bare) >= 4 and not _is_pinyin_name(low):
            for bad, good in swaps:
                if bad in low:
                    trial = low.replace(bad, good, 1)
                    break
            # "Ruigi" is Ruiqi. Only a gi that is the whole last syllable.
            if trial == low and low.endswith("gi") and not low.endswith("ggi"):
                trial = low[:-2] + "qi"
        if trial != low and _is_pinyin_name(trial):
            word = trial[0].upper() + trial[1:]
        fixed.append(word)
    return " ".join(fixed)


def _patient_name_slice(text):
    """Text after a Patient or Name label, cut off at the next field label."""
    match = _find_patient_label(text or "")
    if not match:
        return None
    rest = text[match.end():]
    while rest:
        stop = _PATIENT_VALUE_STOP_RE.search(rest)
        if not stop:
            break
        # "Patient: Gender Molina, Hector" — Gender was read in front of the name.
        if stop.start() <= 2 and re.fullmatch(
            r"G[e]?nder|Sex|Gehder|Gpnder|Gener|Gander",
            stop.group(0),
            re.IGNORECASE,
        ):
            rest = rest[stop.end():]
            continue
        rest = rest[:stop.start()]
        break
    rest = rest.strip(" \t:;-")
    return rest or None


def _parse_last_comma_first(slice_text):
    """Last, First from the patient field only. Stops before a street or city/state."""
    if not slice_text or "," not in slice_text:
        return None
    # "0.4x0.3x0.2 cm, all in one cassette" is a measurement, not a name.
    if re.search(r"\d\s*x\s*\d", slice_text, re.IGNORECASE):
        return None
    text = slice_text.strip()
    cut = _ADDRESS_START_RE.search(text)
    if cut:
        text = text[:cut.start()]
    text = text.strip(" \t,;:-")
    # "pagent Ho, Brandon" — a broken Patient label glued to the last name.
    bits = text.split()
    while bits and _is_patient_scrap(bits[0]):
        bits = bits[1:]
    text = " ".join(bits)
    text = re.sub(r"^[^A-Za-z]+", "", text)
    # "coi Mendez" or "a Rivas" — a short lowercase scrap in front of the real last name.
    text = re.sub(
        r"^(?!(?:de|da|di|la|le|van|von|del)\b)[a-z]{1,4}\s+(?=[A-Z])",
        "",
        text,
    )
    # "Mendez, Female Carla" — Gender landed between the comma and the first name.
    text = re.sub(r",\s*(?:Male|Female)\s+", ", ", text, flags=re.IGNORECASE)
    match = re.match(
        rf"({_NAME_WORD}(?:\s+{_NAME_WORD}){{0,4}})\s*,\s*({_NAME_WORD}(?:\s+{_NAME_WORD}){{0,3}})",
        text,
    )
    if not match:
        return None
    last = match.group(1).strip(" .")
    # "L Ho" — one leftover letter from the Patient label, not part of the surname.
    last_bits = last.split()
    if len(last_bits) > 1 and re.fullmatch(r"[A-Za-z]", last_bits[0]):
        last = " ".join(last_bits[1:])
    first = match.group(2).strip(" .")
    first_bits = []
    for bit in first.split():
        if re.fullmatch(r"[a-z]{1,2}", bit) and bit not in {"de", "da", "di", "la", "le"}:
            continue
        if first_bits and bit.lower() in {"rea", "req", "ree", "spe", "spee"}:
            break
        first_bits.append(bit)
    while (
        len(first_bits) > 1
        and re.sub(r"[^a-z]", "", first_bits[-1].lower()) in _PAGE_REFERRING_SURNAMES
    ):
        first_bits.pop()
    first = " ".join(first_bits)
    first = re.sub(
        r"(?:\s+(?:M\.?D\.?|D\.?O\.?|Ph\.?D\.?|N\.?P\.?|P\.?A\.?|RN))+$",
        "",
        first,
        flags=re.IGNORECASE,
    ).strip(" .")
    if len(last) < 2 or len(first) < 2:
        return None
    if last.lower() in {"cm", "mm"} or first.lower() in {"cm", "mm", "all", "jall", "one", "two"}:
        return None
    if re.fullmatch(r"x+", last, re.IGNORECASE) or re.fullmatch(r"x+", first, re.IGNORECASE):
        return None
    # "Lake View, CA" is a city. "Wo, Chun" and "Lu, Dai" are patients.
    if _is_printed_state(first) or _is_printed_state(last):
        return None
    if _is_ordering_physician(first, last):
        return None
    if any(
        _is_section_word(tok) or _is_credential(tok)
        for tok in (last + " " + first).split()
    ):
        return None
    return _repair_pinyin_given(first), last


# Ordering doctors at this center. A patient line that is only this name
# is the physician column, not the patient.
_ORDERING_PHYSICIANS = {
    ("nimble", "june"),
    ("tendwell", "dale"),
    ("steady", "ivan"),
    ("healwell", "ann"),
    ("curewell", "ben"),
    ("kindly", "fran"),
    ("goodbody", "gus"),
    ("mendall", "cora"),
    ("gently", "lina"),
    ("careful", "edna"),
    ("calmly", "karl"),
    ("brightly", "hana"),
}


# Surnames of the referring doctor on the report being read. A patient who shares
# a doctor's surname is still the patient: "Ann Healwell" only loses Healwell when
# Healwell is the referring doctor on that report.
_PAGE_REFERRING_SURNAMES = set()


def _referring_surnames(lines):
    found = set()
    for line in lines:
        text, _spans = _line_text_and_spans(line)
        match = re.search(
            r"\b(?:Referring|Ordering)\s+Physician\b\s*:?\s*(.*)$",
            text,
            re.IGNORECASE,
        )
        if not match:
            continue
        named = re.search(r"\b([A-Za-z][A-Za-z'\-]{1,20})\s*,\s*[A-Za-z]", match.group(1))
        if named:
            found.add(named.group(1).lower())
    return found


def _is_ordering_physician(first, last):
    last_bit = re.sub(r"[^a-z]", "", (last or "").lower().split()[0] if last else "")
    first_bit = re.sub(r"[^a-z]", "", (first or "").lower().split()[0] if first else "")
    return (last_bit, first_bit) in _ORDERING_PHYSICIANS


def _is_lab_word(tok):
    """Quest / Diagnostics, including OCR such as Siagnostics or Dyagnostics."""
    bare = re.sub(r"[^a-z]", "", (tok or "").lower())
    if bare in {"quest", "diagnostics", "dyagnostics", "siagnostics", "results", "result"}:
        return True
    return bare.endswith("agnostics") and 8 <= len(bare) <= 14


def _is_section_word(tok):
    """Report section words, including OCR such as nicroscop for microscopic."""
    bare = re.sub(r"[^a-z]", "", (tok or "").lower())
    if not bare:
        return False
    if bare in _NOT_NAME_WORD or _is_lab_word(bare):
        return True
    # "microscopic", and OCR such as nicroscop or migroscopic.
    return bool(re.search(r"[mn]?i[cg]roscop", bare))


def _cut_title_words(text):
    """Drop a report title such as PATHOLOGY REPORT- COLON. Keep the name after it."""
    title = {
        "pathology", "report", "colon", "director", "medical", "laboratory",
        "laboratories", "clinical", "comment", "gross", "microscopic",
        "diagnosis", "histology", "electronic",
    }
    kept = []
    for tok in (text or "").split():
        bare = re.sub(r"[^A-Za-z]", "", tok).lower()
        if bare in {"male", "female", "gander", "onder", "gener", "oeraer", "genie", "nie", "gpnder", "genier", "gehder", "gepder"}:
            # "Mendez, Female Carla" — gender landed between the two names.
            if not kept or "," in " ".join(kept):
                continue
            break
        # "Sun Clinical" is the lab. "Sun, Mei Lin" is the patient.
        if bare == "sun" and "," not in tok:
            if not kept:
                continue
            break
        if bare in title or _is_section_word(bare):
            if not kept:
                continue
            break
        if _is_lab_word(bare):
            if not kept:
                continue
            break
        if bare == "information" and "," in " ".join(kept):
            after = " ".join(kept).split(",", 1)[1].strip()
            if not re.search(r"[A-Za-z]", after):
                continue
        if bare in _NOT_NAME_WORD:
            if not kept:
                continue
            break
        kept.append(tok)
    return " ".join(kept)


def _parse_spaced_name(text):
    """'Li Wenhao' right after Patient, when the comma was not read."""
    if not text or "," in text:
        return None
    words = []
    for tok in text.split():
        if _is_credential(tok) or _is_patientish(tok):
            break
        bare = re.sub(r"[^A-Za-z'\-]", "", tok).strip("-'")
        if (
            not bare
            or _is_section_word(bare)
            or not re.fullmatch(_NAME_WORD, bare)
        ):
            break
        words.append(bare)
        if len(words) == 2:
            break
    if len(words) != 2 or len(words[0]) < 2 or len(words[1]) < 2:
        return None
    if _is_printed_state(words[0]) or _is_printed_state(words[1]):
        return None
    return _repair_pinyin_given(words[1]), words[0]


def _parse_patient_words(text):
    """Last, First from a patient field. A missing comma is allowed for two words."""
    if not text:
        return None
    # The medical director sits on the title line. That is not the patient.
    if any(
        _is_credential(tok) or re.sub(r"[^A-Za-z]", "", tok).lower() == "director"
        for tok in text.split()
    ):
        return None
    text = _after_label_colon(text)
    text = re.sub(r"\s*=\s*", " ", text or "")
    text = _cut_title_words(text.strip())
    if not text:
        return None
    # "Li. Wenhao" when the comma was read as a period.
    text = re.sub(
        r"^([A-Za-z][A-Za-z'\-]{1,20})\.\s+([A-Za-z])",
        r"\1, \2",
        text,
        count=1,
    )
    return _parse_last_comma_first(text) or _parse_spaced_name(text)


def _token(word):
    return re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", word.get("text") or "")


def _column_right(lines, anchor_i, anchor_left):
    """Left edge of the next column header on the same row as the patient label."""
    best = None
    anchor_top = lines[anchor_i].get("anchor", 0)
    for line in lines:
        if abs(line.get("anchor", 0) - anchor_top) > 28:
            continue
        for word in line.get("words") or []:
            if word["left"] <= anchor_left + 80:
                continue
            if _COLUMN_HEADER_RE.match(_token(word)):
                if best is None or word["left"] < best:
                    best = word["left"]
    return best


def _split_name_words(words):
    """Words that are still the name, and whether a later field started."""
    kept = []
    for i, word in enumerate(words):
        tok = _token(word)
        nxt = _token(words[i + 1]) if i + 1 < len(words) else ""
        if _COLUMN_HEADER_RE.match(tok):
            return kept, True
        if re.match(r"^(?:Patient|Chart|Pt\.?)$", tok, re.I) and re.match(r"^(?:ID|#|No\.?|Number)$", nxt, re.I):
            return kept, True
        if _PATIENT_VALUE_STOP_RE.match(tok) or tok.lower() in ("dob", "gender", "sex", "age", "phone", "chart", "aka", "fasting"):
            return kept, True
        if tok.isdigit() and len(tok) >= 2 and nxt and re.match(r"^[A-Za-z]", nxt):
            return kept, True
        if _ADDRESS_START_RE.match(word.get("text") or ""):
            return kept, True
        kept.append(word)
    return kept, False


def _words_in_column(line, left, right):
    picked = []
    for word in line.get("words") or []:
        if word["left"] < left - 25:
            continue
        if right is not None and word["left"] >= right - 8:
            continue
        if right is None and word["left"] > left + 900:
            continue
        picked.append(word)
    return picked


def _lone_birth_date(lines):
    """One date in the header that is clearly a birth year, when the DOB label was not read."""
    case_year = None
    texts = []
    for line in lines[:25]:
        text, _spans = _line_text_and_spans(line)
        texts.append(text)
        if case_year is None:
            match = _case_label_match(text)
            if match:
                found = _dates_in_text(text[match.end():match.end() + 24])
                if found:
                    case_year = _date_year(found[0])
    if not case_year:
        for line in lines:
            text, _spans = _line_text_and_spans(line)
            for date in _dates_in_text(text):
                year = _date_year(date)
                if year and year >= 2020:
                    case_year = year
                    break
            if case_year:
                break
    if not case_year:
        return None
    older = []
    for text in texts:
        for date in _dates_in_text(text):
            year = _date_year(date)
            if year and year <= case_year - 15 and date not in older:
                older.append(date)
    if len(older) == 1:
        return older[0]
    return None


def _name_candidates_from_lines(lines):
    """Last, First that belongs to the Patient column. Not the physician or the city."""
    found = []
    seen = set()

    def add(parsed, score, slice_text):
        key = (parsed[0].upper(), parsed[1].upper())
        if key in seen:
            for n, (old, old_score, _where) in enumerate(found):
                if (old[0].upper(), old[1].upper()) == key and score > old_score:
                    found[n] = (parsed, score, slice_text)
            return
        seen.add(key)
        found.append((parsed, score, slice_text))

    for i, line in enumerate(lines):
        text, spans = _line_text_and_spans(line)
        match = _find_patient_label(text)
        if not match:
            continue
        label_words = [word for start, end, word in spans if end > match.start() and start < match.end()]
        if not label_words:
            continue
        anchor_left = min(word["left"] for word in label_words)
        right = _column_right(lines, i, anchor_left)
        after = [word for start, _end, word in spans if start >= match.end() - 1]
        if right is not None:
            after = [word for word in after if word["left"] < right - 8]
        kept, _stopped = _split_name_words(after)
        chunks = [(kept, 100)]
        # The name may be the next row in the column. A DOB or Gender row in
        # between is not a reason to give up.
        if not _parse_patient_words(_line_text_and_spans({"words": kept})[0] if kept else ""):
            bucket = []
            for nxt in lines[i + 1:i + 7]:
                col = _words_in_column(nxt, anchor_left, right)
                if not col:
                    continue
                col_text = _line_text_and_spans({"words": col})[0]
                if _NOT_PATIENT_RE.search(col_text):
                    break
                more, stopped = _split_name_words(col)
                if more:
                    bucket.extend(more)
                blob = _line_text_and_spans({"words": bucket})[0] if bucket else ""
                if _parse_patient_words(blob):
                    chunks.append((list(bucket), 90))
                    break
                if stopped and not more and _SKIP_NAME_LINE_RE.search(col_text):
                    continue
                if stopped or not more:
                    break
            if i > 0:
                above = _words_in_column(lines[i - 1], anchor_left, right)
                above_text = _line_text_and_spans({"words": above})[0] if above else ""
                if above_text and not _NOT_PATIENT_RE.search(above_text):
                    if _parse_patient_words(above_text):
                        chunks.append((above, 80))
            # "BARAJAS," on this line and "SALVADOR" at the start of the next.
            partial = _cut_title_words(_line_text_and_spans({"words": kept})[0] if kept else "")
            if partial.rstrip(" .").endswith(",") and i + 1 < len(lines):
                nxt_words = _words_in_column(lines[i + 1], anchor_left, right) or (lines[i + 1].get("words") or [])
                first_bits = []
                for word in nxt_words:
                    tok = _token(word)
                    if not tok or _PATIENT_VALUE_STOP_RE.match(tok) or tok.lower() in _NOT_NAME_WORD:
                        break
                    if not re.fullmatch(_NAME_WORD, re.sub(r"[^A-Za-z'\-]", "", tok)):
                        break
                    first_bits.append(word)
                    if len(first_bits) == 3:
                        break
                if first_bits:
                    chunks.append((list(kept) + first_bits, 93))
        for words, score in chunks:
            slice_text = _line_text_and_spans({"words": words})[0] if words else ""
            parsed = _parse_patient_words(slice_text)
            if parsed:
                add(parsed, score, slice_text)

    # Same reading on the text itself, so a name still counts when the
    # column positions are off. Physician lines have no Patient / Name label.
    texts = [_line_text_and_spans(line)[0] for line in lines]
    for i, text in enumerate(texts):
        windows = [text]
        if i + 1 < len(texts):
            windows.append(text + " " + texts[i + 1])
        for window in windows:
            slice_text = _patient_name_slice(window)
            parsed = _parse_patient_words(slice_text) if slice_text else None
            if parsed:
                add(parsed, 88, slice_text)
        # The heading "Patient identifiers" or "Patient DIAGNOSIS" is not the
        # name. The real Last, First is often the next line.
        if _find_patient_label(text) and not _parse_patient_words(_patient_name_slice(text) or ""):
            cut = _cut_title_words(_patient_name_slice(text) or "")
            # "Patient: Yuhuan" on this line and "Kuang," on the next.
            given = [
                re.sub(r"[^A-Za-z'\-]", "", tok)
                for tok in cut.split()
                if re.fullmatch(_NAME_WORD, re.sub(r"[^A-Za-z'\-]", "", tok) or "")
            ]
            if len(given) == 1 and "," not in cut and i + 1 < len(texts):
                flipped = re.match(r"([A-Za-z][A-Za-z'\-]{1,20})\s*,", texts[i + 1])
                if flipped and not _parse_patient_words(texts[i + 1]) and not _is_patient_scrap(flipped.group(1)) and not _is_section_word(flipped.group(1)):
                    parsed = _parse_last_comma_first(flipped.group(1) + ", " + given[0])
                    if parsed:
                        add(parsed, 97, flipped.group(1) + ", " + given[0])
            if cut.rstrip(" .").endswith(",") and i + 1 < len(texts):
                extra = []
                for tok in texts[i + 1].split():
                    bare = re.sub(r"[^A-Za-z]", "", tok)
                    if not bare or bare.lower() in _NOT_NAME_WORD or _PATIENT_VALUE_STOP_RE.match(bare):
                        break
                    if not re.fullmatch(_NAME_WORD, bare):
                        break
                    extra.append(bare)
                    if len(extra) == 3:
                        break
                if extra:
                    parsed = _parse_patient_words(cut + " " + " ".join(extra))
                    if parsed:
                        add(parsed, 97, cut + " " + " ".join(extra))
            for nxt in texts[i + 1:i + 6]:
                if (
                    _find_patient_label(nxt)
                    or _DOB_LABEL_RE.search(nxt)
                    or _case_label_match(nxt)
                    or _NOT_CASE_DATE_RE.search(nxt)
                ):
                    break
                parsed = _parse_patient_words(nxt)
                if parsed:
                    add(parsed, 96, nxt)
                    break
    return found


def _date_year(date):
    try:
        return int(str(date)[-4:])
    except (TypeError, ValueError):
        return None


def _case_label_match(text):
    """Earliest Procedure Date / Date Collected on a line."""
    best = None
    for rx in (_DOS_LABEL_RE, _COLLECTED_LABEL_RE):
        match = rx.search(text or "")
        if match and (best is None or match.start() < best.start()):
            best = match
    return best


def _dob_before_case_date(lines):
    """Birth date printed just before the case date.

    The label is often OCR'd as 'aa Date' or 'sh Date' instead of 'Birth Date'.
    A year that is at least 15 years before the case date is the DOB.
    """
    cands = []
    for line in lines:
        text, _spans = _line_text_and_spans(line)
        match = _case_label_match(text)
        if not match:
            continue
        case_dates = _dates_in_text(text[match.end():match.end() + 24])
        if not case_dates:
            continue
        case_year = _date_year(case_dates[0])
        if not case_year:
            continue
        older = [
            date for date in _dates_in_text(text[:match.start()])
            if (_date_year(date) or 9999) <= case_year - 15
        ]
        if not older:
            continue
        cands.append({"value": older[-1], "score": 80, "where": text[:90]})
    return _best_unique(cands, min_score=70, margin=8)


def _is_credential(tok):
    """M.D. / D.O. even when OCR glues it to the next word. Not the surname Do."""
    raw = (tok or "").strip(".,;:")
    if not raw:
        return False
    letters = re.sub(r"[^A-Za-z]", "", raw)
    if letters.upper() not in {"MD", "DO", "PHD", "NP", "PA", "RN"}:
        # "M.D.-Medical" still starts with the credential.
        return bool(re.match(
            r"(?:M\.?\s*D\.?|D\.?\s*O\.?|Ph\.?\s*D\.?|N\.?\s*P\.?|P\.?\s*A\.?)"
            r"(?:[^A-Za-z]|$)",
            raw,
            re.IGNORECASE,
        )) and "." in raw
    # A period, or all capitals: "M.D." / "DO". Title-case "Do" is a name.
    return "." in raw or letters.isupper()


def _is_patientish(tok):
    """'Patient' after OCR damage, such as Patigt, Patent, or Pint. Not Pathology."""
    bare = re.sub(r"[^A-Za-z]", "", tok or "")
    if re.fullmatch(r"Pati[a-z]{1,5}", bare, re.IGNORECASE):
        return True
    return bare.lower() in {"patent", "pint", "bient", "patint", "patlent", "ptient", "pient", "patjent", "patfent"}


def _is_patient_scrap(tok):
    """A broken 'Patient' sitting in front of the real last name. Not the last name itself."""
    if _is_patientish(tok):
        return True
    low = re.sub(r"[^a-z]", "", (tok or "").lower())
    return low in {"piet", "pafent", "pafient", "tient", "pa", "ent", "alent", "paint", "spee", "pagent", "pagient"}


def _after_label_colon(text):
    """'center P bient: Chavez Ortiz, Elena' — the name is after the colon."""
    if not text or ":" not in text or "," not in text:
        return text
    tail = text.rsplit(":", 1)[1].strip()
    if "," in tail and re.search(r"[A-Za-z]{2}", tail):
        return tail
    return text


def _comma_names_in_text(text):
    """Last, First values on a line. Skips a physician name and a city."""
    if not text or "," not in text:
        return []
    text = _after_label_colon(text)
    text = re.sub(r"\s*=\s*", " ", text)
    words = text.split()
    found = []
    extra_stop = {
        "date", "birth", "procedure", "age", "dos", "sex",
        "pathology", "report", "colon", "director", "medical",
        "accessing", "accession", "requisition", "number", "no",
    }

    def name_token(tok):
        if _is_patientish(tok):
            return None
        bare = re.sub(r"[^A-Za-z'\-]", "", tok or "")
        if not bare or bare.lower() in _NOT_NAME_WORD or bare.lower() in extra_stop or _is_lab_word(bare):
            return None
        if not re.fullmatch(_NAME_WORD, bare):
            return None
        return bare

    for i, word in enumerate(words):
        if "," not in word:
            continue
        # "Li,Wenhao" is one word when the comma has no space after it.
        glued = re.fullmatch(r"([A-Za-z][A-Za-z'\-]{1,20}),([A-Za-z][A-Za-z'\-]{1,20})", word.strip("."))
        if glued and glued.group(1).lower() not in _NOT_NAME_WORD and glued.group(2).lower() not in _NOT_NAME_WORD:
            parsed = _parse_last_comma_first(glued.group(1) + ", " + glued.group(2))
            if parsed and not _is_credential(words[i + 1] if i + 1 < len(words) else ""):
                found.append((parsed[0], parsed[1], False))
                continue
        last_words = []
        j = i
        while j >= 0:
            if j < i and "," in words[j]:
                break
            if j < i and _is_patient_scrap(words[j]):
                break
            if _is_patientish(words[j]):
                break
            bare = name_token(words[j])
            if not bare:
                break
            last_words.append(bare)
            j -= 1
            if len(last_words) >= 5:
                break
        last_words.reverse()
        first_words = []
        k = i + 1
        credential = False
        while k < len(words) and "," not in words[k]:
            if _is_credential(words[k]):
                credential = True
                break
            if re.sub(r"[^A-Za-z]", "", words[k]).lower() in {"male", "female", "gander", "onder", "gener", "oeraer", "genie", "nie", "gpnder", "genier", "gehder", "gepder", "rea", "req", "ree", "spe", "spee"}:
                k += 1
                continue
            # "RAMIREZ, Patient Information Information LUCIA"
            if not first_words and (
                _is_patientish(words[k])
                or re.sub(r"[^A-Za-z]", "", words[k]).lower() in {"information", "specimen", "client", "patient"}
                or _is_lab_word(words[k])
            ):
                k += 1
                continue
            letters = re.sub(r"[^A-Za-z]", "", words[k])
            if letters.islower() and len(letters) <= 2 and letters not in {"de", "da", "di", "la", "le"}:
                k += 1
                continue
            bare = name_token(words[k])
            if not bare:
                break
            first_words.append(bare)
            k += 1
            if len(first_words) >= 4:
                break
        if credential or not last_words or not first_words:
            continue
        before = " ".join(words[:i])
        if _NOT_PATIENT_RE.search(before):
            continue
        parsed = _parse_last_comma_first(" ".join(last_words) + ", " + " ".join(first_words))
        if parsed:
            patientish = _is_patientish(words[j]) if j >= 0 else False
            found.append((parsed[0], parsed[1], patientish))
    return found


def _header_name_candidates(lines):
    """Last, First in the report header when the word Patient was not read."""
    end = min(8, len(lines))
    for i, line in enumerate(lines[:25]):
        text, _spans = _line_text_and_spans(line)
        if _case_label_match(text):
            end = min(len(lines), max(end, i + 2))
            break
    found = []
    seen = set()
    for line in lines[:end]:
        text, _spans = _line_text_and_spans(line)
        if _ADDRESS_START_RE.search(text):
            text = text[:_ADDRESS_START_RE.search(text).start()]
        # Nothing after "Referring Physician:" (or Doctor, Pathologist...) is the
        # patient. A garbled Patient line once let the referring physician's name
        # through here as the patient.
        phys = _NOT_PATIENT_RE.search(text)
        if phys:
            text = text[:phys.start()]
        for first, last, patientish in _comma_names_in_text(text):
            key = (first.upper(), last.upper())
            if key in seen:
                continue
            seen.add(key)
            # The first name in the header is the patient. A later one is
            # usually the physician. A garbled "Patient" label outranks both.
            if patientish:
                score = 120
            elif not found:
                score = 94
            else:
                score = 72
            found.append(((first, last), score, text[:90]))
    return found


def _given_extends(short, long):
    """'Rosa Elena' is the full form of 'Rosa'. 'Mei Gander' is not."""
    if not long or not short:
        return False
    if not long.lower().startswith(short.lower() + " "):
        return False
    extra = long[len(short):].split()
    junk = {"gander", "onder", "gender", "male", "female", "gener", "genie", "nie", "gpnder", "genier", "gehder", "gepder"}
    return bool(extra) and all(
        len(re.sub(r"[^A-Za-z]", "", word)) >= 3
        and word.lower() not in junk
        and not _is_section_word(word)
        for word in extra
    )


def _prefer_fuller_given_name(cands):
    """Keep Rosa Elena when an earlier line only read Rosa."""
    best = {}
    order = []
    for cand in cands:
        first, last, dob = cand["value"]
        key = (last.upper(), dob)
        prev = best.get(key)
        if prev is None:
            best[key] = cand
            order.append(key)
            continue
        prev_first = prev["value"][0]
        if _given_extends(prev_first, first):
            best[key] = {**cand, "score": max(cand["score"], prev["score"])}
        elif _given_extends(first, prev_first):
            best[key] = {**prev, "score": max(cand["score"], prev["score"])}
        elif cand["score"] > prev["score"]:
            best[key] = cand
    return [best[key] for key in order]


def _name_dob_from_lines(lines):
    """Patient is Last, First in the header. DOB is the birth date, not the case date."""
    global _PAGE_REFERRING_SURNAMES
    _PAGE_REFERRING_SURNAMES = _referring_surnames(lines)
    dob, _dob_ranked = _date_from_lines(
        lines,
        _DOB_LABEL_RE,
        avoid_res=(_DOS_LABEL_RE, _COLLECTED_LABEL_RE, _SIGNOUT_RE, _NOT_CASE_DATE_RE),
    )
    if not dob:
        dob, _dob_ranked = _dob_before_case_date(lines)
    if not dob:
        dob = _lone_birth_date(lines)
    case_year = None
    texts = []
    for line in lines:
        text, _spans = _line_text_and_spans(line)
        texts.append(text)
        if case_year is None:
            match = _case_label_match(text)
            if match:
                found_dates = _dates_in_text(text[match.end():match.end() + 24])
                if found_dates:
                    case_year = _date_year(found_dates[0])
    cands = []
    for (first, last), score, slice_text in _name_candidates_from_lines(lines):
        this_dob = dob
        if not this_dob:
            in_field = _dates_in_text(slice_text)
            if len(in_field) == 1:
                this_dob = in_field[0]
        if not this_dob and case_year:
            # Quest sometimes prints the birth date on the name line with no DOB label.
            for text in texts:
                if last.upper() not in text.upper():
                    continue
                older = [
                    date for date in _dates_in_text(text)
                    if (_date_year(date) or 9999) <= case_year - 15
                ]
                if len(older) == 1:
                    this_dob = older[0]
                    break
        if not this_dob:
            continue
        cands.append({
            "value": (first, last, this_dob),
            "score": score,
            "where": f"Patient: {slice_text}"[:90],
        })
    cands = _prefer_fuller_given_name(cands)
    value, ranked = _best_unique(cands, min_score=70, margin=5)
    if value:
        return value, ranked
    if not dob:
        return None, ranked
    header = []
    for (first, last), score, where in _header_name_candidates(lines):
        header.append({
            "value": (first, last, dob),
            "score": score,
            "where": f"header: {where}"[:90],
        })
    return _best_unique(_prefer_fuller_given_name(header), min_score=70, margin=12)

# --- END OCR FIELD READERS ---

# Everything the program writes while it runs (logs, history, settings, OCR
# files) lives in app/data/. It all may contain patient information, so it is
# in one place to back up, wipe, or keep out of git.
APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(APP_DIR, "data")
_DATA_ITEMS = ("window_config.json", "processed_files.json", "session_data.txt",
               "ocr_debug.txt", "logs", "ocr_replay")


def _move_old_data(app_dir, data_dir):
    """One-time move of files from their old place next to the script into
    data/. Nothing is overwritten: an item already in data/ is left alone and
    the old one stays where it is. Returns notes for the log."""
    import shutil
    notes = []
    os.makedirs(data_dir, exist_ok=True)
    for name in _DATA_ITEMS:
        old, new = os.path.join(app_dir, name), os.path.join(data_dir, name)
        if not os.path.exists(old):
            continue
        if os.path.exists(new):
            if os.path.isdir(old) and os.path.isdir(new):
                for child in os.listdir(old):
                    src, dst = os.path.join(old, child), os.path.join(new, child)
                    if not os.path.exists(dst):
                        shutil.move(src, dst)
                try:
                    os.rmdir(old)
                except OSError:
                    notes.append(f"Note: some files in {name} were left in place (already in data).")
            else:
                notes.append(f"Note: {name} is in both app and app/data; using the one in data.")
            continue
        try:
            shutil.move(old, new)
            notes.append(f"Moved {name} into the data folder.")
        except OSError as e:
            notes.append(f"Note: could not move {name} into the data folder ({e}).")
    return notes


class MedicalRecordsUploader:
    def __init__(self, root):
        self.root = root
        self._base_title = "Medical Records Upload Automation"
        self.root.title(self._base_title)

        # Worker threads never touch Tk widgets directly. They queue log lines
        # and UI calls here; _pump_ui applies them on the main thread.
        self._main_thread = threading.current_thread()
        self._log_q = queue.Queue()
        self._ui_q = queue.Queue()

        self._script_dir = APP_DIR
        self._data_dir = DATA_DIR
        self._data_move_notes = _move_old_data(APP_DIR, DATA_DIR)
        self._config_path = os.path.join(self._data_dir, "window_config.json")
        self._settings = self._load_settings()
        self._restore_window_geometry()

        self.driver = None
        self.batch_folder = ""
        self.path_folder = ""
        self.processing = False
        self.mode = tk.StringVar(value="Records")  # "Records" or "Pathology"
        self.mode.trace_add("write", lambda *_: (self._update_files_label(), self._update_mode_ui()))
        self.test_mode = tk.BooleanVar(value=False)
        self.auto_close_case = tk.BooleanVar(value=False)
        self.pause_between = tk.IntVar(value=0)
        self.est_secs_per_patient = tk.IntVar(value=30)

        # Processed-files history — persists across sessions so already-uploaded
        # files are skipped if the same batch folder is processed again.
        self._processed_path = os.path.join(self._data_dir, "processed_files.json")
        self._processed_files = self._load_processed_files()

        # MRN pre-scan cache: maps full demo file path -> MRN string
        self.mrn_cache = {}
        # Date-of-service cache: maps full demo file path -> MM/DD/YYYY string (Records mode)
        self.dos_cache = {}
        # Date-collected cache: maps full file path -> MM/DD/YYYY string (Pathology mode)
        self.date_collected_cache = {}
        # Report (Reported / Sign-out) date per file: only an upper limit for the case
        self.report_date_cache = {}
        # Files whose case was chosen without a readable date: path -> (case date, others, search)
        self._no_date_picks = {}
        # OCR replay: every Tesseract result for a file (no images), saved with
        # what finally worked, so past reports can be re-read after a change.
        self._ocr_tape = None
        self._ocr_tapes = {}
        self._ocr_reads = {}
        self.check_files_complete = False
        self._last_ocr_text = ""
        self._last_ocr_text_raw = ""
        self._ocr_debug = []
        # Live countdown state — written by processing thread, read by countdown thread
        self._eta_countdown_secs = 0
        self._eta_prefix = ""
        # Queues for worker<->main thread communication during Check Files and retry phase
        self._mrn_request_q = queue.Queue()
        self._mrn_response_q = queue.Queue()
        self._dialog_polling_active = False
        self._macro_queue = queue.Queue()
        # What already reached the chart this run, so a retry never uploads it twice.
        # Records:   demo file path -> {"mrn", "date", "types": set of attachment types}
        # Pathology: file path      -> {"search", "date"}
        self._uploaded_parts = {}
        self._path_uploaded = {}
        
        # Session data file — cleared on startup so the previous session's log is readable until next launch
        self._session_file_path = os.path.join(self._data_dir, "session_data.txt")
        with open(self._session_file_path, 'w', encoding='utf-8') as f:
            f.write(f"Session started: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("-" * 40 + "\n")

        # Log files go into data/logs/
        self._logs_dir = os.path.join(self._data_dir, "logs")
        os.makedirs(self._logs_dir, exist_ok=True)
        log_filename = f"upload_log_{time.strftime('%Y%m%d_%H%M%S')}.txt"
        log_file_path = os.path.join(self._logs_dir, log_filename)

        # Keep only the last 3 log files, delete older ones
        existing_logs = sorted([
            os.path.join(self._logs_dir, f) for f in os.listdir(self._logs_dir)
            if f.startswith('upload_log_') and f.endswith('.txt')
        ])
        while len(existing_logs) >= 3:
            os.remove(existing_logs.pop(0))
        # Failure screenshots show patient charts: delete any older than 30 days.
        old_shots = 0
        cutoff = time.time() - 30 * 86400
        for name in os.listdir(self._logs_dir):
            if name.startswith("fail_") and name.lower().endswith(".png"):
                path = os.path.join(self._logs_dir, name)
                try:
                    if os.path.getmtime(path) < cutoff:
                        os.remove(path)
                        old_shots += 1
                except OSError:
                    pass
        self._startup_cleanup_note = (
            f"Deleted {old_shots} failure screenshot(s) older than 30 days." if old_shots else "")

        # Keep the file handle open for the session — much faster than
        # opening/closing on every log message
        self._log_file = open(log_file_path, 'a', encoding='utf-8')
        
        self.setup_gui()
        self.root.after(100, self._pump_ui)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        if self._processed_load_error:
            self.log("WARNING: " + self._processed_load_error.replace("\n\n", " "))
            messagebox.showwarning("Processed History Unreadable", self._processed_load_error)
        self.close_existing_chrome()
        self.show_startup_instructions()
        if getattr(self, "_startup_cleanup_note", ""):
            self.log(self._startup_cleanup_note)
        for note in getattr(self, "_data_move_notes", []):
            self.log(note)
        self._apply_saved_settings()
        # Auto-launch Chrome 800 ms after the GUI is visible
        self.root.after(800, self.open_browser)
        # self._start_macro_hotkeys()
        # self.root.after(200, self._poll_macro_queue)
    

    def _on_close(self):
        """Clean up when the window is closed."""
        self._save_settings()
        try:
            if getattr(self, '_hook_handle', None):
                ctypes.windll.user32.UnhookWindowsHookEx(self._hook_handle)
                self._hook_handle = None
        except Exception:
            pass
        try:
            self._log_file.close()
        except Exception:
            pass
        try:
            if self.driver:
                self.driver.quit()
        except Exception:
            pass
        self.root.destroy()

    def _session_log(self, entry):
        """Append one line to the session data file."""
        try:
            with open(self._session_file_path, 'a', encoding='utf-8') as f:
                f.write(f"[{time.strftime('%H:%M:%S')}] {entry}\n")
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    #  Processed-files history                                            #
    # ------------------------------------------------------------------ #

    def _load_processed_files(self):
        """Load the set of already-processed full file paths from disk.

        A missing file is a normal first run. A file that exists but cannot be
        read is NOT treated as empty silently: it is copied aside for recovery
        and self._processed_load_error is set so the user is warned at startup."""
        self._processed_entries = []
        self._processed_load_error = None
        if not os.path.exists(self._processed_path):
            return set()
        try:
            with open(self._processed_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if not isinstance(data, list):
                raise ValueError("expected a list of entries")
        except Exception as e:
            backup = self._processed_path + time.strftime(".unreadable-%Y%m%d_%H%M%S")
            try:
                import shutil
                shutil.copy2(self._processed_path, backup)
                where = f"A copy of the unreadable file was saved as:\n{backup}"
            except Exception:
                where = "The unreadable file could not be copied."
            self._processed_load_error = (
                f"The processed-files history could not be read ({e}).\n\n"
                f"Files uploaded in earlier runs will NOT be skipped, so processing the "
                f"same folder again would upload them a second time.\n\n{where}"
            )
            return set()
        # Support both old entries (filename only) and new entries (filepath)
        self._processed_entries = [e for e in data if isinstance(e, dict)]
        paths = set()
        for entry in self._processed_entries:
            if "filepath" in entry:
                paths.add(entry["filepath"])
            elif "filename" in entry:
                paths.add(entry["filename"])
        return paths

    def _write_processed_atomic(self):
        """Write the history to a temp file, then swap it in. A crash or power
        loss mid-write leaves the previous complete file in place."""
        tmp = self._processed_path + ".tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(self._processed_entries, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self._processed_path)

    def _mark_processed(self, filepath):
        """Record a full file path as successfully processed and persist to disk."""
        self._processed_files.add(filepath)
        existing = {e.get("filepath", e.get("filename", "")) for e in self._processed_entries}
        if filepath in existing:
            return
        self._processed_entries.append({
            "filepath":  filepath,
            "filename":  os.path.basename(filepath),
            "timestamp": time.strftime('%Y-%m-%d %H:%M:%S'),
            "mode":      self.mode.get()
        })
        try:
            self._write_processed_atomic()
        except Exception as e:
            self.log(f"⚠ Could not save processed-files history: {e}")

    def clear_processed_history(self):
        """Wipe the processed-files history (called from the GUI button)."""
        self._processed_files = set()
        self._processed_entries = []
        try:
            if os.path.exists(self._processed_path):
                os.remove(self._processed_path)
        except Exception:
            pass
        self.log("Processed files history cleared — all files will be re-processed.")

    def _load_settings(self):
        """Read window_config.json (window size + remembered options)."""
        try:
            with open(self._config_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            return cfg if isinstance(cfg, dict) else {}
        except Exception:
            return {}

    def _restore_window_geometry(self):
        """Apply saved window size/position, or fall back to the default."""
        default = "950x750"
        try:
            self.root.geometry(self._settings.get("geometry", default))
        except Exception:
            self.root.geometry(default)

    def _apply_saved_settings(self):
        """Restore the options used last time. Test Mode is deliberately not
        remembered: it should be switched on on purpose each time."""
        s = self._settings
        try:
            if s.get("url"):
                self.url_entry.delete(0, tk.END)
                self.url_entry.insert(0, s["url"])
            if s.get("tesseract_path"):
                self.tesseract_entry.delete(0, tk.END)
                self.tesseract_entry.insert(0, s["tesseract_path"])
            if s.get("mode") in ("Records", "Pathology"):
                self.mode.set(s["mode"])
            if self.mode.get() == "Records" and "auto_close_case" in s:
                self.auto_close_case.set(bool(s["auto_close_case"]))
            if isinstance(s.get("pause_between"), int):
                pause = s["pause_between"]
                # The old default was 1 s; the script now waits for SIS itself.
                # Move the untouched old default to 0 once; any other value is kept.
                if pause == 1 and not s.get("pause_default_v2"):
                    pause = 0
                self.pause_between.set(max(0, min(30, pause)))
            folder = s.get("batch_folder")
            if folder and os.path.isdir(folder):
                self._select_batch_folder(folder, announce=False)
        except Exception as e:
            self.log(f"Note: could not restore saved settings: {e}")
        # Show the Settings section if the user had it open, or if Tesseract
        # can't be found (so the wrong path is visible right away).
        if s.get("show_settings") or not os.path.isfile(self.tesseract_entry.get()):
            self._toggle_settings(show=True)

    def _save_settings(self):
        """Persist window size/position and the current options."""
        try:
            pause = int(self.pause_between.get())
        except Exception:
            pause = self._settings.get("pause_between", 0)
        try:
            self._settings.update({
                "geometry":        self.root.winfo_geometry(),
                "mode":            self.mode.get(),
                "auto_close_case": bool(self.auto_close_case.get()),
                "pause_between":   pause,
                "batch_folder":    self.batch_folder or self._settings.get("batch_folder", ""),
                "url":             self.url_entry.get().strip(),
                "tesseract_path":  self.tesseract_entry.get().strip(),
                "show_settings":   bool(self._settings_visible),
                "pause_default_v2": True,
            })
            tmp = self._config_path + ".tmp"
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self._settings, f, indent=2)
            os.replace(tmp, self._config_path)
        except Exception:
            pass

    def close_existing_chrome(self):
        """Check for SeleniumProfile lock file and notify user"""
        try:
            lock_file = os.path.join(CHROME_PROFILE_DIR, "lockfile")
            singleton_lock = os.path.join(CHROME_PROFILE_DIR, "Default", "Singleton Lock")
            
            found_locks = [lock for lock in [lock_file, singleton_lock] if os.path.exists(lock)]
            
            if found_locks:
                messagebox.showwarning(
                    "Chrome Profile In Use",
                    "A Chrome window using the SeleniumProfile is already open.\n\n"
                    "Please close it — the browser will launch automatically once it is closed."
                )
                self.log("WARNING: SeleniumProfile Chrome window is already open — auto-launch skipped.")
            
        except Exception as e:
            self.log(f"Note: Could not check profile lock: {str(e)}")

    def show_startup_instructions(self):
        """Display startup instructions in the log"""
        self.log("  MEDICAL RECORDS UPLOAD AUTOMATION")
        self.log("=" * 55)
        self.log("  Click 'Browse' to select your batch folder")
        self.log("  containing the scanned PDF files")
        self.log("-" * 55)
        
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
        self.url_entry.insert(0, "https://example.siscomplete.cloud/yourcenter/")
        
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

    def open_browser(self):
        try:
            self.log("Opening Chrome browser...")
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
            
            self.driver = webdriver.Chrome(options=options)
            self.driver.get(self.url_entry.get())
            self.log("Please log in to SIS Complete, Switch to Nursing Mode")
            # Give time to sign in before pointing at the next step.
            self.root.after(5000, lambda: self.log("Click 'Start Processing' to begin uploads"))
        except Exception as e:
            self.log(f"ERROR: Failed to open browser: {str(e)}")
            messagebox.showerror("Error", f"Failed to open browser:\n{str(e)}")
    
    def close_browser(self):
        if self.driver:
            self.driver.quit()
            self.driver = None
            self.log("Browser closed")
    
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

    def check_files(self):
        """Scan every facesheet in the batch folder for its MRN.
        Files that fail OCR prompt the user for a manual entry."""
        if not self.batch_folder:
            messagebox.showerror("Error", "Please select a batch folder first")
            return

        # Reset state
        self.mrn_cache = {}
        self.dos_cache = {}
        self.date_collected_cache = {}
        self.report_date_cache = {}
        self.check_files_complete = False
        self._check_left_out = set()
        self._check_stop = False
        self._ocr_debug = []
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
            pdf_files = sorted([f for f in os.listdir(self.batch_folder) if f.lower().endswith('.pdf')])

            if mode == "Records":
                scan_files = [pdf_files[i] for i in range(0, len(pdf_files), 3)]
                label = "facesheet(s)"
            else:
                scan_files = pdf_files
                label = "specimen file(s)"

            if self.test_mode.get():
                scan_files = scan_files[:1]
                label = f"{label} (TEST MODE — first file only)"

            self.log(f"\n{'='*60}")
            self.log(f"CHECK FILES [{mode}]: Scanning {len(scan_files)} {label}...")
            self.log(f"{'='*60}")

            success_count = 0
            # (filename, full_path, ocr_hint) for every file that failed OCR
            failed_items = []

            # ── Phase 1: scan everything, no blocking prompts ─────────────
            for idx, filename in enumerate(scan_files, 1):
                full_path = os.path.join(self.batch_folder, filename)
                if self._check_stop:
                    return self._end_check_stopped()

                if full_path in self._processed_files:
                    self.log(f"  [{idx}/{len(scan_files)}] {filename}  ↷ already processed — skipping")
                    success_count += 1
                    continue

                self.log(f"  [{idx}/{len(scan_files)}] {filename}")

                if mode == "Records":
                    result = self.extract_mrn_from_pdf(full_path)
                    # Always extract date of service right after OCR (whether MRN found or not)
                    dos = self._extract_date_of_service()
                    if dos:
                        self.dos_cache[full_path] = dos
                    found = bool(result)
                    display = f"MRN: {result}" if result else None
                else:
                    result = self._pathology_search_from_pdf(full_path)
                    # Always extract date collected right after OCR (whether the ID was found or not)
                    dc = self._extract_date_collected()
                    if dc:
                        self.date_collected_cache[full_path] = dc
                    if getattr(self, "_structured_report_date", None):
                        self.report_date_cache[full_path] = self._structured_report_date
                    found = bool(result)
                    display = f"Search: {result}" if result else None

                self._record_ocr_debug(
                    filename, result if found else None,
                    self.date_collected_cache.get(full_path) or self.dos_cache.get(full_path),
                )
                self._note_ocr_read(full_path, result if found else None,
                                    self.date_collected_cache.get(full_path) or self.dos_cache.get(full_path))

                if found:
                    self.mrn_cache[full_path] = result
                    self.log(f"    ✓ {display}")
                    success_count += 1
                else:
                    self.log(f"    ✗ Could not extract — will prompt after scan")
                    failed_items.append((filename, full_path, self._last_ocr_text_raw))

            # ── Phase 2: report all failures, then prompt one by one ──────
            skipped = []
            if failed_items:
                self.log(f"\n{'─'*60}")
                self.log(f"SCAN COMPLETE — {len(failed_items)} file(s) need manual input:")
                for i, (fn, _, _) in enumerate(failed_items, 1):
                    self.log(f"  {i}. {fn}")
                self.log(f"{'─'*60}")

                for filename, full_path, ocr_hint in failed_items:
                    self.log(f"\n  Prompting for: {filename}")
                    self._mrn_request_q.put((filename, full_path, ocr_hint, "", None))
                    result = self._mrn_response_q.get()  # blocks until user responds

                    if result == "__STOP__":
                        self.log(f"  — Check Files stopped by user")
                        self._dialog_polling_active = False
                        self._ui(self._set_checking_state, False)
                        self._ui(lambda: self.check_status_label.config(
                            text="Stopped by user", foreground="orange"))
                        return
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
                        success_count += 1
                    else:
                        self.log(f"  — Skipped")
                        skipped.append(filename)

            # ── Phase 3: look every patient up in SIS (opens charts, uploads nothing)
            sis_note = self._check_patients_in_sis(mode, scan_files, skipped)
            if sis_note == "__STOP__":
                return
            success_count = sum(1 for f in scan_files
                                if (os.path.join(self.batch_folder, f) in self.mrn_cache
                                    and os.path.join(self.batch_folder, f) not in self._check_left_out)
                                or os.path.join(self.batch_folder, f) in self._processed_files)

            # ── Summary ───────────────────────────────────────────────────
            unit = "MRNs" if mode == "Records" else "patients"
            self.log(f"\n{'='*60}")
            self.log(f"Check Files complete: {success_count}/{len(scan_files)} {unit} ready")
            if sis_note:
                self.log(sis_note)
            if skipped:
                self.log(f"Skipped ({len(skipped)}):")
                for f in skipped:
                    self.log(f"  • {f}")
            self.log(f"{'='*60}")
            debug_path = self._write_ocr_debug()
            if debug_path:
                self.log(f"OCR debug saved: {debug_path}")
                self.log("Attach that file, or click Copy OCR Debug, when a name or date is wrong.")

            self.check_files_complete = True
            self._dialog_polling_active = False

            status_text = f"✓ {success_count}/{len(scan_files)} {unit} ready"
            color = "green" if not skipped else "orange"
            self._ui(lambda: self.check_status_label.config(text=status_text, foreground=color))
            self._ui(self._set_checking_state, False)

        except Exception as e:
            self.log(f"ERROR in Check Files: {str(e)}")
            self._dialog_polling_active = False
            self._ui(lambda: self.check_status_label.config(
                text="Check failed — see log", foreground="red"))
            self._ui(self._set_checking_state, False)

    def _end_check_stopped(self):
        self.log("  — Check Files stopped by user")
        self._dialog_polling_active = False
        self._ui(self._set_checking_state, False)
        self._ui(lambda: self.check_status_label.config(text="Stopped by user", foreground="orange"))
        return None

    def _sis_ready(self):
        """True when Chrome is open on SIS with the patient search box showing."""
        if not self.driver:
            return False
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

    def _sis_check_one(self, mode, full_path, search, date):
        """Find this patient and the case the run would use, the same way the
        run does, without uploading anything.
        Returns (problem or None, better search text or None)."""
        wait = WebDriverWait(self.driver, 15)
        self._last_failure_hint = ""
        self._fallback_row_text = None
        self._dismiss_blockers()
        box = self._find_search_box(wait)
        box.click()
        box.send_keys(Keys.CONTROL + 'a')
        box.send_keys(Keys.DELETE)
        box.send_keys(search)
        if not self._click_search_result(wait, search):
            hint = getattr(self, "_last_failure_hint", "") or ""
            nobody = "no visible patient" in hint
            if not (mode == "Pathology" and nobody
                    and self._path_search_by_last_name(wait, search)):
                if nobody:
                    return (f"SIS found no patient for '{search}'"
                            + (" (the last name + DOB search found no match either)."
                               if mode == "Pathology" else "."), None)
                return (hint or f"More than one patient matches '{search}'.", None)
        try:
            WebDriverWait(self.driver, 15).until(EC.presence_of_element_located(
                (By.CSS_SELECTOR, ".panel-default.ng-isolate-scope")))
        except TimeoutException:
            return ("The chart opened but no case showed on it.", None)
        time.sleep(0.5)   # let Angular finish drawing the case panels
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

    def _check_patients_in_sis(self, mode, scan_files, skipped):
        """Check Files phase 3. Every patient is looked up in SIS now, so a wrong
        name, MRN or missing case is asked about here instead of mid-run.
        Returns a summary line, "" when SIS was not open, or "__STOP__"."""
        self._check_left_out = set()
        todo = [(f, os.path.join(self.batch_folder, f)) for f in scan_files]
        todo = [(f, fp) for f, fp in todo
                if fp in self.mrn_cache and fp not in self._processed_files]
        if not todo:
            return ""
        if not self._sis_ready():
            return ("Note: SIS was not open (or not signed in), so patients were not "
                    "looked up in SIS. The run will check them as it goes.")
        self.log(f"\n{'='*60}")
        self.log(f"CHECKING {len(todo)} PATIENT(S) IN SIS (nothing is uploaded)")
        self.log(f"{'='*60}")
        date_of = (self.dos_cache if mode == "Records" else self.date_collected_cache).get
        problems, unchecked = [], 0
        for idx, (filename, fp) in enumerate(todo, 1):
            if self._check_stop:
                return self._end_check_stopped() or "__STOP__"
            search = self.mrn_cache[fp]
            self.log(f"  [{idx}/{len(todo)}] {filename}: {search}")
            try:
                problem, better = self._sis_check_one(mode, fp, search, date_of(fp))
            except Exception as e:
                unchecked += 1
                self.log(f"    ⚠ Could not check ({str(e).splitlines()[0][:80]}) — "
                         f"the run will try it as usual")
                continue
            if better and better != search:
                self.mrn_cache[fp] = better
                self.log(f"    ✓ SIS lists this patient as '{better}' — the run will search that")
            if problem:
                self.log(f"    ✗ {problem}")
                problems.append((filename, fp, problem))
            else:
                self.log("    ✓ Patient and case found")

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
                self._mrn_request_q.put((filename, fp, hint, current, "Check in SIS"))
                answer = self._mrn_response_q.get()
                if answer == "__STOP__":
                    return self._end_check_stopped() or "__STOP__"
                if not answer:
                    self._check_left_out.add(fp)
                    skipped.append(filename)
                    self.log("  — Skipped: left out of the run (not marked as done)")
                    break
                current = answer.strip()
                self.log(f"  Checking again: {current}")
                try:
                    problem, better = self._sis_check_one(mode, fp, current, date_of(fp))
                except Exception as e:
                    problem, better = f"Could not check ({str(e).splitlines()[0][:80]})", None
                if not problem:
                    self.mrn_cache[fp] = better or current
                    self.log(f"  ✓ Patient and case found — the run will use '{self.mrn_cache[fp]}'")
                    fixed += 1
                    break
                self.log(f"  ✗ {problem}")
        ok = len(todo) - len(problems) - unchecked + fixed
        note = f"SIS check: {ok}/{len(todo)} patient(s) and cases found"
        if unchecked:
            note += f", {unchecked} could not be checked"
        if self._check_left_out:
            note += f", {len(self._check_left_out)} left out of the run"
        return note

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

    # ------------------------------------------------------------------ #
    #  Profile completeness check + Sign Department (close case)          #
    # ------------------------------------------------------------------ #

    REQUIRED_ATTACHMENT_TYPES = {
        "Facesheet + receipt",
        "ID + Insurance Cards",
        "Medical Record",
        "Signed Op Note",
    }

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

    def _find_panel_by_date(self, target_date, closest_fallback=False):
        """Find the case-details accordion panel whose Date label matches
        target_date (MM/DD/YYYY). Expands the Past cases section first if it
        is collapsed. Returns the matching WebElement, or None.

        When closest_fallback=True and no exact match is found, returns the panel
        whose date is closest to target_date (used by Pathology mode)."""
        try:
            # Expand the Past section if it exists and is collapsed
            try:
                past_toggle = self.driver.find_element(
                    By.CSS_SELECTOR, "h4.past-future-title"
                )
                icon = past_toggle.find_element(By.CSS_SELECTOR, "i.glyphicon")
                if "glyphicon-plus" in (icon.get_attribute("class") or ""):
                    self.driver.execute_script("arguments[0].click();", past_toggle)
                    time.sleep(0.5)
            except Exception:
                pass  # No Past section or already expanded

            panels = self.driver.find_elements(
                By.CSS_SELECTOR, ".panel-default.ng-isolate-scope"
            )
            panels_with_dates = []
            for panel in panels:
                try:
                    date_spans = panel.find_elements(
                        By.CSS_SELECTOR, ".row.date-info span.ng-binding"
                    )
                    if date_spans:
                        date_str = date_spans[0].text.strip()
                        if date_str == target_date:
                            return panel
                        panels_with_dates.append((panel, date_str))
                except Exception:
                    continue

            # No exact match — use closest date if requested
            if closest_fallback and panels_with_dates:
                from datetime import datetime
                try:
                    target_dt = datetime.strptime(target_date, "%m/%d/%Y")
                    closest_panel, closest_date = min(
                        panels_with_dates,
                        key=lambda x: abs(
                            (datetime.strptime(x[1], "%m/%d/%Y") - target_dt).days
                        )
                    )
                    gap = abs((datetime.strptime(closest_date, "%m/%d/%Y") - target_dt).days)
                    if gap > 7:
                        self.log(
                            f"    ✗ Closest case is {closest_date}, {gap} days from {target_date} — not using it"
                        )
                        return None
                    self.log(
                        f"    ⚠ No exact match for {target_date} — using closest panel: {closest_date} ({gap}d)"
                    )
                    return closest_panel
                except Exception:
                    pass  # Unparseable date strings — fall through to None

            return None
        except Exception as e:
            self.log(f"    ⚠ _find_panel_by_date error: {e}")
            return None

    def _most_recent_case_panel(self):
        """Newest case on screen. Used only when the facesheet has no printed date."""
        try:
            try:
                past_toggle = self.driver.find_element(By.CSS_SELECTOR, "h4.past-future-title")
                icon = past_toggle.find_element(By.CSS_SELECTOR, "i.glyphicon")
                if "glyphicon-plus" in (icon.get_attribute("class") or ""):
                    self.driver.execute_script("arguments[0].click();", past_toggle)
                    time.sleep(0.5)
            except Exception:
                pass
            newest = None
            newest_dt = None
            newest_text = None
            from datetime import datetime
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
                if newest_dt is None or dt > newest_dt:
                    newest, newest_dt, newest_text = panel, dt, text
            return newest, newest_text
        except Exception as e:
            self.log(f"    ⚠ _most_recent_case_panel error: {e}")
            return None, None

    def _check_all_phase_times(self):
        """Return True if all 6 time slots (Start+End for Pre-Operative, Operative,
        and Recovery) are filled in on the case summary page.
        Empty slots have the 'not-started' CSS class and no visible text."""
        try:
            cells = self.driver.find_elements(
                By.CSS_SELECTOR, "table.module-times td.time-data"
            )
            if len(cells) < 6:
                return False
            for cell in cells:
                classes = cell.get_attribute("class") or ""
                if "not-started" in classes or not cell.text.strip():
                    return False
            return True
        except Exception:
            return False

    def _sign_modal_text(self):
        """Text of the sign-error dialog that contains the Override button."""
        try:
            return self.driver.execute_script("""
                var btn = document.querySelector("[data-test-id='sign-modal-override-btn']");
                if (!btn) return '';
                var node = btn;
                var best = '';
                while (node) {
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
        try:
            # Step 1: Click the Facesheet home button to get to the case summary
            self.log(f"    Close case: clicking Facesheet home button...")
            home_btn = WebDriverWait(self.driver, 8).until(
                EC.element_to_be_clickable((By.ID, "facesheet-home-button"))
            )
            self.driver.execute_script("arguments[0].click();", home_btn)
            time.sleep(1.5)

            # Check whether all 3 phases have Start+End times (determines override eligibility)
            has_all_times = self._check_all_phase_times()
            if has_all_times:
                self.log(f"    ✓ All 3 phases have Start/End times — will override if validation error appears")
            else:
                self.log(f"    — Phase times incomplete — will not override validation errors")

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
                        or (panel_body and "in" not in (panel_body[0].get_attribute("class") or ""))
                    )
                    if is_collapsed:
                        self.log(f"    Close case: Expanding collapsed case panel...")
                        toggle = sign_panel.find_element(By.CSS_SELECTOR, "a.accordion-toggle")
                        self.driver.execute_script("arguments[0].click();", toggle)
                        time.sleep(1)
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
                    self.log(f"    Close case: ⚠ No panel for date {target_date} — using first sign icon")

            # Step 2: Click the sign pencil icon to open the confirmation popup
            self.log(f"    Close case: clicking Sign Case icon...")
            if sign_icon_el is None:
                sign_icon_el = WebDriverWait(self.driver, 8).until(
                    EC.element_to_be_clickable((By.ID, "cdetails_unsign_icon"))
                )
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
                err_el = self.driver.find_element(*err_sel)
                err_text = err_el.text.strip()
                self.log(f"    ⚠ Sign blocked by SIS: {err_text}")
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
                    time.sleep(1.5)
                    self.log(f"    ✓ Case signed via override for MRN {mrn}")
                    return True

                # Phase times incomplete — dismiss the error modal and give up
                self.log(f"    — Phase times incomplete: dismissing error modal (not overriding).")
                self._click_sign_popup_ok()
                self._click_sign_confirmation_no()
                self.log(f"    — Case NOT closed for MRN {mrn}: validation errors + incomplete phase times.")
                return False

            except TimeoutException:
                # No error modal — case signed successfully
                self.log(f"    ✓ Case closed successfully for MRN {mrn}")
                return True

        except TimeoutException as e:
            self.log(
                f"    ⚠ Close case timed out for MRN {mrn} — "
                f"a required button was not found or not clickable. "
                f"Detail: {str(e).splitlines()[0]}"
            )
            return False
        except Exception as e:
            self.log(f"    ✗ Close case error for MRN {mrn}: {e}")
            return False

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

    def _attachment_rows_text(self, settle=0.4, timeout=2.0):
        """Text of each row in the case's attachment list, once the list stops
        changing (or after `timeout`). [] if the list can't be read."""
        xpath = "//td[contains(@class,'file-type')]/ancestor::tr[1]"
        deadline = time.time() + timeout
        last, since, rows = -1, time.time(), []
        while True:
            try:
                rows = [re.sub(r"\s+", " ", el.text or "").strip()
                        for el in self.driver.find_elements(By.XPATH, xpath)]
            except StaleElementReferenceException:
                rows = []
            except Exception:
                return []
            if len(rows) != last:
                last, since = len(rows), time.time()
            elif time.time() - since >= settle or time.time() >= deadline:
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

    def _dismiss_blockers(self):
        """Close an error popup, a WalkMe announcement, or a leftover attachment
        dialog. Never signs or overrides."""
        if not self.driver:
            return
        closed = []
        walkme = self._close_walkme()
        if walkme:
            closed.append(f"SIS announcement (WalkMe, {walkme})")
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
            if self.driver.find_elements(By.CSS_SELECTOR, ".modal.in"):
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
        import difflib
        m = re.match(r"^\s*([^,]+?)\s*,\s*(.+?)\s+(\d{2}/\d{2}/\d{4})\s*$", search_string or "")
        if not m:
            return False          # a chart ID / MRN search — nothing to fall back to
        last, first, dob = m.group(1).strip(), m.group(2).strip(), m.group(3)
        if len(re.sub(r"[^A-Za-z]", "", last)) < 2:
            return False
        norm = lambda t: re.sub(r"[^a-z]", "", t.lower())
        self.log(f"    Step 2: No patient for the full name — searching last name '{last}' "
                 f"and matching DOB {dob}...")
        queries = [last]
        initial = re.sub(r"[^A-Za-z]", "", first)[:1]
        if initial:
            # A common surname fills SIS's list (40 rows seen) before the right
            # patient shows; "Last, F" narrows it. Used only when the list is full.
            queries.append(f"{last}, {initial.upper()}")
        hits = []
        for qi, query in enumerate(queries):
            search_box = self._find_search_box(wait)
            search_box.click()
            search_box.send_keys(Keys.CONTROL + 'a')
            search_box.send_keys(Keys.DELETE)
            search_box.send_keys(query)
            rows = self._wait_search_rows(20)
            self.log(f"    Step 2: Search '{query}' showed {len(rows)} row(s)")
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

    def _click_search_result(self, wait, must_contain):
        """Click the patient row that matches. One row is clicked. Several rows require a unique match."""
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
        self.log(
            f"    Search returned {len(visible)} row(s): "
            + " | ".join(text[:60] for text in texts[:5])
        )
        if len(visible) == 1:
            self.driver.execute_script("arguments[0].click();", visible[0])
            return True
        needle = re.sub(r"\s+", " ", must_contain or "").strip().lower()
        digits = re.sub(r"\D", "", must_contain or "")
        name_part = re.sub(r"\d{1,2}/\d{1,2}/\d{2,4}", "", needle).strip(" ,")
        parts = [part for part in re.split(r"[\s,]+", name_part) if len(part) > 2]
        hits = []
        for el, text in zip(visible, texts):
            low = text.lower()
            digits_in_row = re.sub(r"\D", "", text)
            if digits and len(digits) >= 4 and digits in digits_in_row:
                hits.append(el)
            elif needle and needle in low:
                hits.append(el)
            elif parts and all(part in low for part in parts):
                hits.append(el)
        if len(hits) == 1:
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

    def _reviewed_button_count(self):
        try:
            return len(self.driver.find_elements(
                By.CSS_SELECTOR, "button[ng-click='specResCtrl.onReviewed(attachment,true)']"))
        except Exception:
            return 0

    def _click_reviewed_for_file(self, file_path, allow_last_guess=True):
        """Scroll the specimen list and click Reviewed on the report just uploaded.

        allow_last_guess=False (retry without a new upload): only click a button
        whose row names this file, or the only button on the page.
        On failure self._reviewed_miss is "none" (no button at all) or
        "ambiguous" (buttons exist, none clearly belongs to this file)."""
        self._reviewed_miss = None
        base = os.path.basename(file_path)
        stem = os.path.splitext(base)[0]
        # The new row is under the bottle list. Scroll every tall inner panel
        # to the bottom so those Reviewed buttons exist in view.
        self._scroll_specimen_lists()
        time.sleep(0.15)
        buttons = []
        for _try in range(3):
            buttons = []
            for btn in self.driver.find_elements(
                By.CSS_SELECTOR, "button[ng-click='specResCtrl.onReviewed(attachment,true)']"
            ):
                try:
                    buttons.append(btn)
                except StaleElementReferenceException:
                    continue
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
            low = holder_text.lower()
            if stem.lower() in low or base.lower() in low:
                matched.append(btn)
        if len(matched) == 1:
            target = matched[0]
            self.log("    Step 7: Reviewed button is on the row for this file")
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
        self._scroll_into_panel(target)
        time.sleep(0.1)
        self.driver.execute_script(
            "angular.element(arguments[0]).triggerHandler('click');", target
        )
        time.sleep(0.5)   # kept: lets SIS save Reviewed before the next search
        return True

    def upload_single_attachment(self, file_path, attachment_type, wait):
        """Upload a single attachment with specified type"""
        try:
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

            if not self._wait_attachment_type(attachment_type):
                seen = self._visible_attachment_types()
                if seen:
                    raise Exception(
                        f"'{attachment_type}' did not appear in the attachment list. "
                        f"List shows: {', '.join(sorted(seen))}"
                    )
                self.log(f"      ⚠ Could not re-read the attachment list to confirm {attachment_type}")

            self.log(f"      ✓ Successfully uploaded {attachment_type}")

        except Exception as e:
            self.log(f"      ✗ Failed to upload {attachment_type}: {str(e)}")
            raise
    
    def upload_patient_files(self, mrn, demo_file, insurance_file, records_file, date_of_service=None):
        """Upload three files for a patient using Selenium - following exact workflow"""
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
            search_box = self._find_search_box(wait)
            search_box.click()
            search_box.send_keys(Keys.CONTROL + 'a')
            search_box.send_keys(Keys.DELETE)

            # Step 2: Enter MRN number
            self.log(f"    Step 2: Entering MRN {mrn}...")
            search_box.send_keys(mrn)
            
            # Step 3: Select the patient profile from dropdown
            self.log(f"    Step 3: Selecting patient profile...")
            if not self._click_search_result(wait, mrn):
                if "no visible patient" in (getattr(self, "_last_failure_hint", "") or ""):
                    self._last_failure_hint = (
                        f"SIS found NO patient with MRN {mrn}. Retrying the same number will "
                        f"fail again — check the MRN on the scan and type the correct one.")
                raise Exception(f"Could not uniquely select a patient for MRN {mrn}")

            # Wait for the Attachments button to appear — confirms patient page loaded
            wait.until(EC.element_to_be_clickable(
                (By.XPATH, "//div[@ng-click='CaseDetailsCtrl.attachmentsClick()']")
            ))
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
            panel_body = matched_panel.find_elements(By.CSS_SELECTOR, ".panel-collapse")
            is_collapsed = (
                bool(matched_panel.find_elements(By.CSS_SELECTOR, "i.case-expand-icon.glyphicon-plus"))
                or (panel_body and "in" not in (panel_body[0].get_attribute("class") or ""))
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
                time.sleep(1)
                self.log(f"    Step 4b: Un-Sign Department completed.")
            except TimeoutException:
                self.log(f"    Step 4b: \'Un-Sign Department\' not present, skipping.")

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

            uploads = [
                ("Steps 5-9",   demo_file,      "Facesheet + receipt"),
                ("Steps 10-14", insurance_file, "ID + Insurance Cards"),
                ("Steps 15-19", records_file,   "Medical Record"),
            ]
            # Duplicate guard: a row already showing this scan's file name AND type
            # means it is on the case already (e.g. history was cleared and re-run).
            existing_rows = self._attachment_rows_text()
            for steps, path, att_type in uploads:
                if att_type in prior["types"]:
                    self.log(f"    {steps}: {att_type} was uploaded on an earlier attempt — skipping")
                    continue
                if any(self._row_names_file(row, path) and att_type.lower() in row.lower()
                       for row in existing_rows):
                    self.log(f"    {steps}: {os.path.basename(path)} is already attached to this "
                             f"case as {att_type} — not uploading it again")
                    prior["types"].add(att_type)
                    continue
                self.log(f"    {steps}: Uploading {att_type}...")
                self.upload_single_attachment(path, att_type, wait)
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

                if is_complete:
                    self.log(f"    ✓ All required file types present — attempting to close case")
                    if not self.sign_department(wait, mrn, target_date=target_date):
                        reason = getattr(self, "_last_sign_incomplete", None)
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

            return True

        except TimeoutException as e:
            self.log(f"    ERROR: Timeout while uploading for MRN {mrn}: {str(e).splitlines()[0]}")
            self._note_failure(f"records upload MRN {mrn}")
            return False
        except Exception as e:
            self.log(f"    ERROR: Upload failed for MRN {mrn}: {str(e)}")
            self.log(f"    Stack trace: {traceback.format_exc()}")
            self._note_failure(f"records upload MRN {mrn}")
            return False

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

    def _case_panels_with_dates(self):
        """Every case panel on the patient page: panel, date, canceled, activity score."""
        try:
            past_toggle = self.driver.find_element(By.CSS_SELECTOR, "h4.past-future-title")
            icon = past_toggle.find_element(By.CSS_SELECTOR, "i.glyphicon")
            if "glyphicon-plus" in (icon.get_attribute("class") or ""):
                self.driver.execute_script("arguments[0].click();", past_toggle)
                time.sleep(0.5)
        except Exception:
            pass   # no Past section, or already open
        cases = []
        for panel in self.driver.find_elements(By.CSS_SELECTOR, ".panel-default.ng-isolate-scope"):
            try:
                spans = panel.find_elements(By.CSS_SELECTOR, ".row.date-info span.ng-binding")
                text = spans[0].text.strip() if spans else ""
                canceled = any(b.text.strip().lower() == "canceled"
                               for b in panel.find_elements(By.CSS_SELECTOR, ".canceled-badge"))
                score = (len(panel.find_elements(By.CSS_SELECTOR, "th.phase-of-care.completed"))
                         + len(panel.find_elements(By.CSS_SELECTOR, "td.time-data:not(.not-started)")))
            except StaleElementReferenceException:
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
            search_box = self._find_search_box(wait)
            search_box.click()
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
            wait.until(EC.presence_of_element_located(
                (By.CSS_SELECTOR, ".panel-default.ng-isolate-scope")))
            time.sleep(0.5)  # let Angular finish rendering all panels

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
                    or (panel_body and "in" not in (panel_body[0].get_attribute("class") or ""))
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
            if prior and prior["search"] != search_string:
                self.log(
                    f"    ⚠ An earlier attempt already uploaded this report to the patient "
                    f"found by '{prior['search']}'. Uploading it to this patient as well."
                )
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

            # Done was accepted: the report is in the chart. Remember it so a
            # retry only clicks Reviewed instead of uploading a duplicate.
            self._path_uploaded[file_path] = {"search": search_string}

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
                self.log(f"    Step 6: New Reviewed button not seen yet — continuing")

            # Step 7: Reviewed — scroll to the new report and press it.
            # No Reviewed button means the upload did not finish.
            step = "7 (Reviewed button)"
            self.log(f"    Step 7: Clicking Reviewed...")
            if not self._click_reviewed_for_file(file_path):
                self.log("    ✗ No Reviewed button — this file is not complete")
                self._last_failure_hint = (
                    "The report was uploaded, but Reviewed could not be clicked. Retry clicks "
                    "Reviewed only (no second upload). If you mark it Reviewed by hand, click Skip."
                )
                self._note_failure(step)
                return False
            self.log("    ✓ Specimen result uploaded and reviewed")
            return True

        except TimeoutException as e:
            self.log(f"    ERROR: Timeout at Step {step}")
            self.log(f"    Detail: {str(e).splitlines()[0]}")
            self._note_failure(step)
            return False
        except Exception as e:
            self.log(f"    ERROR: {str(e)}")
            self.log(f"    Stack trace: {traceback.format_exc()}")
            self._note_failure(step)
            return False

    def process_path_batch(self):
        """Process all specimen result PDFs in the path folder."""
        finished = False
        _eta_stop = None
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

            if self.test_mode.get():
                pdf_files = pdf_files[:1]
                self.log("=" * 60)
                self.log("TEST MODE: Processing only the first path file")
                self.log("=" * 60)

            total = len(pdf_files)
            self._ui(self.progress_bar.configure, maximum=total, value=0)
            successful = 0
            already_done_files = []   # filenames already processed (previous run)
            failed_path_items = []    # (file_path, filename, search_string, date_collected) — upload failures, retry-able
            skipped_path_files = []   # (filename) — OCR failed, user skipped (no search string)
            user_skipped_path = []    # (filename, search_string) — user skipped during retry
            failure_hints = {}        # file_path -> why THIS file failed (shown in its retry box)
            self._no_date_picks = {}  # file_path -> case chosen without a readable date
            self._path_uploaded = {}
            batch_start_time = time.time()
            self._timing_begin()

            # Per-second ETA countdown thread
            _eta_stop = threading.Event()
            threading.Thread(target=self._run_eta_countdown, args=(_eta_stop,), daemon=True).start()
            avg_secs = float(self.est_secs_per_patient.get())
            total_elapsed = 0.0
            files_timed = 0

            wait = WebDriverWait(self.driver, 15)

            self.log(f"\n{'='*60}")
            self.log(f"START PATH: Processing {total} specimen result file(s)")
            self.log(f"{'='*60}")

            reached = 0
            for idx, filename in enumerate(pdf_files, 1):
                if not self.processing:
                    self.log("Processing stopped by user")
                    break
                reached = idx

                file_path = os.path.join(folder, filename)
                files_left_now = total - (idx - 1)
                self._eta_countdown_secs = int(avg_secs * files_left_now)
                self._eta_prefix = f"File {idx}/{total}: {filename}"
                self._ui(self.progress_bar.configure, value=idx)
                self._ui(self._set_title_progress, f"{idx}/{total}")

                self.log(f"\n--- File {idx}/{total}: {filename}")

                # Skip if already uploaded in a previous run
                if file_path in self._processed_files:
                    self.log(f"  ↷ Already processed — skipping")
                    already_done_files.append(filename)
                    continue
                if self.check_files_complete and file_path in self._check_left_out:
                    self.log(f"  ↷ Skipped in Check Files (SIS check) — leaving it out")
                    user_skipped_path.append((filename, "skipped in Check Files"))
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
                    self._record_ocr_debug(filename, search_string, date_collected)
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
                            break
                        if search_string:
                            self.log(f"  ✓ Search string (manual): {search_string}")
                        else:
                            self.log(f"  — Skipped")
                            skipped_path_files.append(filename)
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
                pause = self.pause_between.get()
                if pause > 0 and idx < total:
                    for p_remaining in range(pause, 0, -1):
                        if not self.processing:
                            break
                        self._eta_prefix = f"Next file in {p_remaining}s"
                        time.sleep(1)

            # ── Retry phase ──────────────────────────────────────────────────────
            if failed_path_items and self.processing:
                self.log(f"\n{'='*60}")
                self.log(f"RETRY PHASE: {len(failed_path_items)} failed upload(s)")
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
                            still_failed.extend(failed_path_items[i:])
                            self._dialog_polling_active = False
                            failed_path_items = still_failed
                            break

                        if response is None:
                            self.log(f"  — Skipped (marked as processed)")
                            self._mark_processed(fp)
                            user_skipped_path.append((fn, current_ss))
                            break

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
                    else:
                        # Main Stop pressed mid-retry: keep this file in the failed list.
                        still_failed.append((fp, fn, current_ss, dc))
                        continue
                    # propagate __STOP__ break out of the outer for loop
                    if response == "__STOP__":
                        break

                self._dialog_polling_active = False
                failed_path_items = still_failed

            # Stop the countdown thread and clear the display
            _eta_stop.set()
            self._eta_countdown_secs = 0
            self._eta_prefix = ""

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
            self.log(f"Successful:             {successful}")
            self.log(f"Failed:                 {len(failed_path_items)}")
            self.log(f"Skipped (no OCR/input): {len(skipped_path_files)}")
            self.log(f"Skipped by user:        {len(user_skipped_path)}")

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
            failed_paths = {fp for fp, _fn, _ss, _dc in failed_path_items}
            no_date_ok = [(fp, v) for fp, v in self._no_date_picks.items() if fp not in failed_paths]
            for fp, (case_date, others, ss) in no_date_ok:
                rows.append(("Check case", os.path.basename(fp), f"Search: {ss}",
                             f"Collected date unreadable — attached to the {case_date} case"
                             + (f"; {others} other case(s) were possible" if others else ""), fp))
            counts = [("Successful", successful),
                      ("Case picked without a date (check)", len(no_date_ok)),
                      ("Failed", len(failed_path_items)),
                      ("No name / DOB", len(skipped_path_files)),
                      ("Skipped by you", len(user_skipped_path)),
                      ("Already processed earlier", len(already_done_files)),
                      ("Not reached (stopped)", total - reached)]
            note = "Test mode: only the first file was processed." if self.test_mode.get() else ""
            finished = True
            self._ui(self.progress_var.set, "Stopped" if stopped else "Complete")
            self._ui(self._show_run_results, "Pathology", time_str, counts, rows, stopped, note,
                     not_reached=total - reached, unit="file")

        except Exception as e:
            self.log(f"CRITICAL ERROR: {str(e)}")
            self.log(f"Stack trace:\n{traceback.format_exc()}")
            self._ui(messagebox.showerror, "Error", f"Critical error:\n{str(e)}")
        finally:
            if _eta_stop:
                _eta_stop.set()
            self.processing = False
            self._ui(self._set_processing_state, False)
            if not finished:
                self._ui(self._set_title_progress, None)

    def start_path_processing(self):
        self.processing = True
        self._set_processing_state(True)
        threading.Thread(target=self.process_path_batch, daemon=True).start()

    def process_batch(self):
        """Main processing function"""
        finished = False
        _eta_stop = None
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
            
            if len(pdf_files) % 3 != 0:
                if not self._ui_wait(messagebox.askyesno, "Warning", 
                    f"Found {len(pdf_files)} files, which is not divisible by 3.\nContinue anyway?"):
                    return
            
            # Test mode: only process first patient
            if self.test_mode.get():
                pdf_files = pdf_files[:3]
                self.log("="*60)
                self.log("TEST MODE: Processing only the first patient")
                self.log("="*60)
            
            num_patients = len(pdf_files) // 3
            self._ui(self.progress_bar.configure, maximum=num_patients, value=0)
            
            successful = 0
            skipped_patients = []   # (patient_num, filename) — already processed
            user_skipped = []       # (patient_num, filename, mrn) — skipped by user during retry
            failed_upload_items = []  # (patient_num, mrn, demo_file, insurance_file, records_file, date_of_service)
            mrn_failed_files = []   # (patient_num, filename)
            self._close_case_failures = []   # (mrn, filename) — sign_department returned False
            self._incomplete_profiles = []   # (mrn, filename, missing_set) — profile missing required files
            failure_hints = {}               # demo_file -> why THIS patient failed (shown in its retry box)
            self._uploaded_parts = {}
            batch_start_time = time.time()
            self._timing_begin()

            # Per-second ETA countdown thread
            _eta_stop = threading.Event()
            threading.Thread(target=self._run_eta_countdown, args=(_eta_stop,), daemon=True).start()
            avg_secs = float(self.est_secs_per_patient.get())  # updated from actual elapsed
            total_elapsed = 0.0
            patients_timed = 0

            reached = 0
            # Process in groups of 3
            for i in range(0, len(pdf_files), 3):
                if not self.processing:
                    self.log("Processing stopped by user")
                    break

                patient_num = (i // 3) + 1
                reached = patient_num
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
                self.log(f"PATIENT {patient_num}/{num_patients}")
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
                    self._note_ocr_read(demo_file, mrn, date_of_service)
                    if date_of_service:
                        self.log(f"  ✓ Date of Service: {date_of_service}")
                    else:
                        self.log(f"  ⚠ Date of Service not found — will open the most recent case")

                if not mrn:
                    self.log(f"  ✗ ERROR: Could not extract MRN from demographics file")
                    self.log(f"  TIP: Run 'Check Files' first to pre-scan and fix MRN issues")
                    mrn_failed_files.append((patient_num, pdf_files[i]))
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
                pause = self.pause_between.get()
                if pause > 0 and i + 3 < len(pdf_files):  # Don't pause after last patient
                    self.log(f"  Pausing for {pause} seconds before next patient...")
                    for p_remaining in range(pause, 0, -1):
                        if not self.processing:
                            break
                        self._eta_prefix = f"Next patient in {p_remaining}s"
                        time.sleep(1)
            
            # ── Retry phase ──────────────────────────────────────────────────────
            if failed_upload_items and self.processing:
                self.log(f"\n{'='*60}")
                self.log(f"RETRY PHASE: {len(failed_upload_items)} failed upload(s)")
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

                        if response == "__STOP__":
                            self.log("  — Retry stopped by user")
                            self.processing = False
                            still_failed.extend(failed_upload_items[i:])
                            self._dialog_polling_active = False
                            failed_upload_items = still_failed
                            break

                        if response is None:
                            self.log(f"  — Skipped (marked as processed)")
                            self._mark_processed(p_demo)
                            user_skipped.append((p_num, os.path.basename(p_demo), current_mrn))
                            break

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
                            self.log(f"  ✗ Still failed — prompting again...")
                    else:
                        # Main Stop pressed mid-retry: keep this patient in the failed list.
                        still_failed.append((p_num, current_mrn, p_demo, p_ins, p_rec, p_dos))
                        continue
                    # propagate __STOP__ break out of the outer for loop
                    if response == "__STOP__":
                        break

                self._dialog_polling_active = False
                failed_upload_items = still_failed

            # Stop the countdown thread and clear the display
            _eta_stop.set()
            self._eta_countdown_secs = 0
            self._eta_prefix = ""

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
            self.log(f"Already processed:      {len(skipped_patients)} (skipped)")
            self.log(f"Successful:             {successful}")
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

            if self.test_mode.get():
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
                rows.append(("Case not closed", fn, f"MRN {mrn}", "Close case did not succeed",
                             os.path.join(folder, fn)))
            for mrn, fn, missing in self._incomplete_profiles:
                rows.append(("Incomplete profile", fn, f"MRN {mrn}",
                             "Missing: " + ", ".join(sorted(missing)), os.path.join(folder, fn)))
            counts = [("Successful", successful),
                      ("Failed", total_failed),
                      ("Skipped by you", len(user_skipped)),
                      ("Case not closed", len(self._close_case_failures)),
                      ("Incomplete profiles", len(self._incomplete_profiles)),
                      ("Already processed earlier", len(skipped_patients)),
                      ("Not reached (stopped)", num_patients - reached)]
            note = "Test mode: only the first patient was processed." if self.test_mode.get() else ""
            finished = True
            self._ui(self.progress_var.set, "Stopped" if stopped else "Complete")
            self._ui(self._show_run_results, "Records", time_str, counts, rows, stopped, note,
                     not_reached=num_patients - reached, unit="patient")
            
        except Exception as e:
            self.log(f"CRITICAL ERROR: {str(e)}")
            self.log(f"Stack trace:\n{traceback.format_exc()}")
            self._ui(messagebox.showerror, "Error", f"Critical error:\n{str(e)}")
        finally:
            if _eta_stop:
                _eta_stop.set()
            self.processing = False
            self._ui(self._set_processing_state, False)
            if not finished:
                self._ui(self._set_title_progress, None)
    
    def _set_processing_state(self, active):
        """Enable or disable buttons based on whether processing is running.
        Called with False only when the worker thread has really finished."""
        self._run_active = active
        if active:
            self.start_btn['state'] = 'disabled'
            self.stop_btn.config(state='normal', text="Stop")
            self.check_btn['state'] = 'disabled'
        else:
            self.start_btn['state'] = 'normal'
            self.stop_btn.config(state='disabled', text="Stop")
            self.check_btn['state'] = 'normal'

    def _set_checking_state(self, active):
        """While Check Files is scanning, Start stays off: both share the
        manual-input dialogs, and a run would use a half-built cache."""
        self._checking = active
        self.check_btn['state'] = 'disabled' if active else 'normal'
        if not getattr(self, "_run_active", False):
            self.start_btn['state'] = 'disabled' if active else 'normal'
            # Stop also ends a Check Files scan (it can take a few minutes now
            # that it looks every patient up in SIS).
            self.stop_btn.config(state='normal' if active else 'disabled', text="Stop")

    def start_processing(self):
        if getattr(self, "_run_active", False):
            return   # a run is still finishing — never drive Chrome twice
        self.processing = True
        self._set_processing_state(True)
        self._set_title_progress("Starting")
        self._save_settings()
        if self.mode.get() == "Pathology":
            threading.Thread(target=self.process_path_batch, daemon=True).start()
        else:
            threading.Thread(target=self.process_batch, daemon=True).start()

    def stop_processing(self):
        if getattr(self, "_checking", False) and not getattr(self, "_run_active", False):
            self._check_stop = True
            self.stop_btn.config(state='disabled', text="Stopping…")
            self.log("Stopping Check Files after the current file...")
            return
        if not getattr(self, "_run_active", False):
            return
        self.processing = False
        # Start stays disabled until the worker actually ends (its finally
        # block calls _set_processing_state(False)); otherwise a second run
        # could start while this one is still clicking in Chrome.
        self.stop_btn.config(state='disabled', text="Stopping…")
        self.log("Stopping after current patient... (Start unlocks when it's finished)")

    # ------------------------------------------------------------------
    # Macro Hotkeys  (F6 = Sign Case,  F10 = Delete File)
    # ------------------------------------------------------------------

    # def _start_macro_hotkeys(self):
    #     """Install a low-level keyboard hook on the main thread.
    #
    #     Running the hook on the main thread (rather than a background thread) is
    #     critical: tkinter's mainloop — and any nested event loop opened by
    #     simpledialog — pumps Windows messages naturally, so the callback fires
    #     without ever competing for the GIL.  A background-thread hook causes the
    #     callback to block waiting for the GIL whenever a modal dialog is open,
    #     which makes Windows time out and drop every keypress system-wide."""
    #     user32 = ctypes.windll.user32
    #
    #     WH_KEYBOARD_LL = 13
    #     WM_KEYDOWN     = 0x0100
    #     WM_SYSKEYDOWN  = 0x0104
    #     VK_F6          = 0x75
    #     VK_F10         = 0x79
    #
    #     class KBDLLHOOKSTRUCT(ctypes.Structure):
    #         _fields_ = [
    #             ("vkCode",      wintypes.DWORD),
    #             ("scanCode",    wintypes.DWORD),
    #             ("flags",       wintypes.DWORD),
    #             ("time",        wintypes.DWORD),
    #             ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    #         ]
    #
    #     HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_int,
    #                                   wintypes.WPARAM, wintypes.LPARAM)
    #
    #     def _callback(nCode, wParam, lParam):
    #         if nCode >= 0 and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
    #             vk = KBDLLHOOKSTRUCT.from_address(lParam).vkCode
    #             if vk == VK_F6:
    #                 self._macro_queue.put("sign_case")
    #                 return 1  # suppress — key never reaches Chrome or any other app
    #             if vk == VK_F10:
    #                 self._macro_queue.put("delete_file")
    #                 return 1
    #         return user32.CallNextHookEx(None, nCode, wParam, lParam)
    #
    #     # Keep a strong reference so the callback is never garbage-collected
    #     self._hook_proc = HOOKPROC(_callback)
    #     self._hook_handle = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc, None, 0)
    #     if not self._hook_handle:
    #         self.log("[Hotkey] ERROR: could not install keyboard hook")
    #     else:
    #         self.log("Hotkeys active — F6: Sign Case | F10: Delete File")

    # def _poll_macro_queue(self):
    #     """Called every 100 ms on the Tk main thread to dispatch hotkey actions."""
    #     try:
    #         while not self._macro_queue.empty():
    #             action = self._macro_queue.get_nowait()
    #             if action == "sign_case":
    #                 threading.Thread(target=self._sign_case_macro, daemon=True).start()
    #             elif action == "delete_file":
    #                 self._delete_file_macro()
    #     finally:
    #         self.root.after(100, self._poll_macro_queue)

    def _get_dos_from_page(self):
        """Read the DOS value from <strong>DOS</strong><span>MM/DD/YYYY</span> on the page."""
        try:
            el = WebDriverWait(self.driver, 5).until(
                EC.presence_of_element_located((
                    By.XPATH,
                    "//strong[contains(text(),'DOS')]/following-sibling::span[1]",
                ))
            )
            return el.text.strip()
        except TimeoutException:
            return None

    def _sign_case_macro(self):
        """F6: read DOS from the current page and sign the case."""
        if not self.driver:
            self.log("[F6] No browser open.")
            return
        try:
            dos = self._get_dos_from_page()
            self.log(f"[F6] DOS: {dos}")
            wait = WebDriverWait(self.driver, 10)
            self.sign_department(wait, mrn="macro", target_date=dos)
        except Exception:
            self.log(f"[F6] Error: {traceback.format_exc()}")

    def _delete_file_macro(self):
        """F10: show a dropdown dialog for count + start row, then delete in a loop."""
        if not self.driver:
            self.log("[F10] No browser open.")
            return

        # ── Build the dialog ──────────────────────────────────────────────
        dialog = tk.Toplevel(self.root)
        dialog.title("Delete Files")
        dialog.resizable(False, False)
        dialog.withdraw()   # hide while building — prevents partial-render flash

        options = [str(n) for n in range(1, 11)]  # "1" … "10"
        result = [None, None]  # [loop_count, start_index]

        pad = {"padx": 12, "pady": 6}

        ttk.Label(dialog, text="How many files to delete?").grid(
            row=0, column=0, sticky=tk.W, **pad)
        count_var = tk.StringVar(value="3")
        count_box = ttk.Combobox(dialog, textvariable=count_var,
                                 values=options, state="readonly", width=6)
        count_box.grid(row=0, column=1, sticky=tk.W, **pad)

        ttk.Label(dialog, text="Start from row #:").grid(
            row=1, column=0, sticky=tk.W, **pad)
        start_var = tk.StringVar(value="1")
        start_box = ttk.Combobox(dialog, textvariable=start_var,
                                 values=options, state="readonly", width=6)
        start_box.grid(row=1, column=1, sticky=tk.W, **pad)

        def on_ok(event=None):
            result[0] = int(count_var.get())
            result[1] = int(start_var.get())
            dialog.destroy()

        def on_cancel(event=None):
            dialog.destroy()

        btn_frame = ttk.Frame(dialog)
        btn_frame.grid(row=2, column=0, columnspan=2, pady=(0, 10))
        ttk.Button(btn_frame, text="Delete", width=10, command=on_ok).pack(
            side=tk.LEFT, padx=6)
        ttk.Button(btn_frame, text="Cancel", width=10, command=on_cancel).pack(
            side=tk.LEFT, padx=6)

        dialog.bind("<Return>", on_ok)
        dialog.bind("<Escape>", on_cancel)

        # Calculate size, centre over main window, then show fully rendered
        dialog.update_idletasks()
        self.root.update_idletasks()
        rx = self.root.winfo_rootx() + self.root.winfo_width() // 2
        ry = self.root.winfo_rooty() + self.root.winfo_height() // 2
        dx = rx - dialog.winfo_width() // 2
        dy = ry - dialog.winfo_height() // 2
        dialog.geometry(f"+{dx}+{dy}")
        dialog.deiconify()          # reveal fully-built window at correct position
        dialog.attributes("-topmost", True)
        dialog.grab_set()
        dialog.lift()
        dialog.focus_force()

        dialog.wait_window()
        # ── Dialog closed ─────────────────────────────────────────────────

        if result[0] is None:   # cancelled
            return
        threading.Thread(
            target=self._run_delete_loop,
            args=(result[0], result[1]),
            daemon=True,
        ).start()

    def _run_delete_loop(self, loop_count, start_index):
        """Delete loop: always targets the same row slot; list shifts up after each delete."""
        self.log(f"[F10] Deleting {loop_count}x from row {start_index}")
        idx = start_index - 1  # 0-based
        for i in range(loop_count):
            try:
                wait = WebDriverWait(self.driver, 10)
                chevrons = wait.until(EC.presence_of_all_elements_located((
                    By.CSS_SELECTOR, "span.fa-chevron-circle-down.context-icon",
                )))
                if idx >= len(chevrons):
                    self.log(f"[F10] Only {len(chevrons)} deletable row(s) remain; stopping.")
                    break
                self.driver.execute_script(
                    "angular.element(arguments[0]).triggerHandler('click');", chevrons[idx]
                )
                time.sleep(0.4)
                delete_links = self.driver.find_elements(
                    By.XPATH, "//a[contains(@ng-click,'deleteAttachment')]"
                )
                visible_delete = next((l for l in delete_links if l.is_displayed()), None)
                if not visible_delete:
                    self.log(f"[F10] Delete link not visible at row {start_index}; stopping.")
                    break
                self.driver.execute_script(
                    "angular.element(arguments[0]).triggerHandler('click');", visible_delete
                )
                time.sleep(0.4)
                yes_btn = wait.until(EC.element_to_be_clickable((
                    By.CSS_SELECTOR, "[data-test-id='error-notification-yes-btn']",
                )))
                self.driver.execute_script("arguments[0].click();", yes_btn)
                # Wait for the row to actually disappear before moving to the next delete
                old_count = len(chevrons)
                try:
                    wait.until(lambda d: len(d.find_elements(
                        By.CSS_SELECTOR, "span.fa-chevron-circle-down.context-icon"
                    )) < old_count)
                except TimeoutException:
                    time.sleep(1.0)  # fallback if DOM doesn't update in time
                self.log(f"[F10] Deleted row {start_index} ({i + 1}/{loop_count})")
            except StaleElementReferenceException:
                time.sleep(0.3)
                continue
            except Exception:
                self.log(f"[F10] Error: {traceback.format_exc()}")
                break
        self.log("[F10] Delete macro complete.")


if __name__ == "__main__":
    root = tk.Tk()
    app = MedicalRecordsUploader(root)
    root.mainloop()