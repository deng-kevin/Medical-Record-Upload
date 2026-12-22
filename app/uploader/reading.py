"""Reading names, DOBs, MRNs, chart IDs and dates from OCR text lines.
Pure functions: no browser, no window, no files."""
import re
import threading
import time

# --- OCR FIELD READERS (pure) ---
# Read a value that sits next to its own label. Never take the first
# number/name/date on the page — that is what was filing the wrong patient.

_DIGIT_FIX = str.maketrans({
    "O": "0", "o": "0", "Q": "0", "D": "0",
    "I": "1", "l": "1", "|": "1", "!": "1",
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
    r"|(?<!Sign-)(?<!Sign\s)(?:^|[\s:])[^A-Za-z\s]{0,3}"
    # …but not another short label: Rpt Date, Svc Date, Adm Date, Rec Date and the like.
    r"(?!(?:rpt|svc|srv|adm|eff|dos|exp|rec|rcv|col|end|due|req|ord|ref|run|lab|pay|ins)\s)"
    r"[A-Za-z]{1,3}\s+Date\b"
    # "Date: 03/09/1961" when Birth was not read. A 19xx year is not the case date.
    r"|(?:^|[\s:])Date(?=\s*:?\s*\d{1,2}[/\-\.]\d{1,2}[/\-\.]19\d{2})",
    re.IGNORECASE,
)
_REAL_DOB_LABEL_RE = re.compile(r"D\.?O\.?B|Birth|Born", re.IGNORECASE)
# The blood test form's heading: "DOB AGE SEX CHART NO. SAMPLE NO.", its values printed under it.
_AGE_SEX_HEADING_RE = re.compile(r"AGE[\W_]*SEX\b.*(?:CHART|SAMPLE)", re.IGNORECASE)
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
    # Header words beside the name on referral / requisition copies (a despeckled
    # second read once took "…, SUN REFERRED" for a name).
    "referred", "referral", "ordering", "ordered", "requisition", "provider",
    "attending", "facility", "insurance", "amended", "preliminary",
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
    for match in re.finditer(r"(\d{1,2})([/\-\.])(\d{1,2})([/\-\.])(\d{2,4})", "".join(masked)):
        if {match.group(2), match.group(4)} == {".", "-"}:
            continue                      # "8.4-10.2" is a lab's normal range, not a date
        date = _format_date_parts(match.group(1), match.group(3), match.group(5))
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
        # The next line only when the label line itself has no number: a ZIP code or
        # phone part below a printed MRN must not tie with it.
        if i + 1 < len(lines) and not _digit_runs(after):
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
            # "…ST CT  DATE" (a street's Court, then the heading "Collection Date") looks
            # like a garbled "Birth Date". Without a real birth label, a date of the last
            # two years is the collection or report date, never the patient's birth date.
            if (label_re is _DOB_LABEL_RE and not _REAL_DOB_LABEL_RE.search(match.group(0))
                    and (_date_year(dates[0]) or 0) >= time.localtime().tm_year - 2):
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
        and re.sub(r"[^a-z]", "", first_bits[-1].lower()) in _page_referring_surnames()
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


# Ordering doctors at this center, from app/data/site.json (kept out of git).
# A patient line that is only this name is the physician column, not the patient.
from .local_config import ORDERING_PHYSICIANS as _ORDERING_PHYSICIANS  # noqa: E402


# Surnames of the referring doctor on the report being read. A patient who shares
# a doctor's surname is still the patient: "Ann Healwell" only loses Healwell when
# Healwell is the referring doctor on that report.
# The referring doctors' surnames on the page being read, per reading thread
# (Check Files reads several reports at once: one report's doctors never leak
# into another's patient name).
_PAGE_REFERRING = threading.local()


def _page_referring_surnames():
    return getattr(_PAGE_REFERRING, "surnames", set())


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


def _dob_under_age_sex(lines):
    """Birth date on a blood test form: beside or right under "DOB AGE SEX CHART NO.
    SAMPLE NO.", where the word DOB is often not read. None when there is not exactly
    one date there, or it is too recent to be the patient's."""
    this_year = time.localtime().tm_year
    for i, line in enumerate(lines[:25]):
        text, _spans = _line_text_and_spans(line)
        if not _AGE_SEX_HEADING_RE.search(text):
            continue
        dates = _dates_in_text(text)
        if not dates and i + 1 < len(lines):
            dates = _dates_in_text(_line_text_and_spans(lines[i + 1])[0])
        if len(dates) != 1:
            return None
        year = _date_year(dates[0])
        if year > this_year:                 # "06/11/28": printed with two digits, so 1928
            return f"{dates[0][:-4]}{year - 100}"
        return dates[0] if year < this_year - 2 else None
    return None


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
            # A lab's logo read as "avs gettte, SUN": a printed last name has a capital.
            if last.islower() and not patientish:
                continue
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
    _PAGE_REFERRING.surnames = _referring_surnames(lines)
    dob, _dob_ranked = _date_from_lines(
        lines,
        _DOB_LABEL_RE,
        avoid_res=(_DOS_LABEL_RE, _COLLECTED_LABEL_RE, _SIGNOUT_RE, _NOT_CASE_DATE_RE),
    )
    if not dob:
        dob = _dob_under_age_sex(lines)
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


_FACESHEET_NAME_RE = re.compile(
    r"\bName\s*[:;]\s*([A-Za-z][A-Za-z'\- ]*?)\s*,\s*([A-Za-z][A-Za-z'\-. ]*?)\s+(?:Sex|Gender)\b",
    re.IGNORECASE)


def _facesheet_name(lines):
    """(Last, First) from a facesheet's "Name: LAST, FIRST [MIDDLE] Sex: … MRN: …"
    line, or None. On 68 saved real facesheets: all 68 read as SIS lists the
    patient (first name, or first name and middle initial)."""
    for ln in lines or []:
        m = _FACESHEET_NAME_RE.search(ln.get("text") or "")
        if m:
            # "First M." -> "First M", as searches are typed ("Last, First M DOB").
            last, first = m.group(1).strip(), re.sub(r"\s+", " ", m.group(2).replace(".", " ")).strip()
            if len(re.sub(r"[^A-Za-z]", "", last)) >= 2 and re.sub(r"[^A-Za-z]", "", first):
                return last, first
    return None


def _patient_dob(lines):
    """The facesheet's DOB, for checking the MRN against SIS, or None. None also
    when two DOB labels on the page give different dates (a guarantor's or an
    insured's DOB): then nothing is checked, rather than a right MRN refused."""
    best = _date_from_lines(lines, _DOB_LABEL_RE, avoid_res=(_DOS_LABEL_RE,))[0]
    if not best:
        return None
    seen = set()
    for ln in lines or []:
        text = ln.get("text") or ""
        for m in _DOB_LABEL_RE.finditer(text):
            after = _dates_in_text(text[m.end():m.end() + 40])
            if after:
                seen.add(after[0])
    return best if seen <= {best} else None


__all__ = ['_patient_dob', '_facesheet_name', '_ADDRESS_RE', '_ADDRESS_START_RE', '_BAD_NAME_PREFIX_RE', '_CHART_LABEL_RE', '_CHART_REJECT_RE', '_COLLECTED_LABEL_RE', '_COLUMN_HEADER_RE', '_DIGIT_FIX', '_DOB_LABEL_RE', '_DOS_LABEL_RE', '_ID_STOP_RE', '_MRN_LABEL_RE', '_MRN_REJECT_RE', '_NAME_ONLY_RE', '_NAME_WORD', '_NOT_CASE_DATE_RE', '_NOT_NAME_WORD', '_NOT_PATIENT_RE', '_ORDERING_PHYSICIANS', '_PAGE_REFERRING', '_page_referring_surnames', '_PATIENT_LABEL_RE', '_PATIENT_VALUE_STOP_RE', '_PINYIN', '_PINYIN_LONG', '_REPORT_DATE_RE', '_SIGNOUT_RE', '_SKIP_NAME_LINE_RE', '_STATE_ABBR', '_after_label_colon', '_bare_header_id', '_best_unique', '_case_label_match', '_chart_id_from_lines', '_column_right', '_comma_names_in_text', '_cut_title_words', '_date_from_lines', '_date_year', '_dates_in_text', '_digit_runs', '_dob_before_case_date', '_find_patient_label', '_format_date_parts', '_given_extends', '_header_name_candidates', '_is_credential', '_is_lab_word', '_is_ordering_physician', '_is_patient_scrap', '_is_patientish', '_is_pinyin_name', '_is_printed_state', '_is_section_word', '_line_text_and_spans', '_lone_birth_date', '_mrn_from_lines', '_name_candidates_from_lines', '_name_dob_from_lines', '_parse_last_comma_first', '_parse_patient_words', '_parse_spaced_name', '_patient_name_slice', '_prefer_fuller_given_name', '_referring_surnames', '_repair_pinyin_given', '_split_name_words', '_stitch_split_year', '_token', '_words_in_column', 're']
