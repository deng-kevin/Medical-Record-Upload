import os, importlib.util, sys
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
def L(text): return [{"text": t} for t in text.strip().splitlines()]
ok = True
def chk(n, c):
    global ok; ok &= bool(c); print(("PASS " if c else "FAIL ") + n)
# Report 017 as OCR'd: garbled Patient line, physician on Referring line (names replaced with stand-ins)
r017 = L("""a Sun Clinical Laboratories
1234 Example Ave., Lake View, CA, 9
|PATHOLOGY REPORT- EGD
Patient: Foster De, MD
Gender: Female
Birth Date: 09/09/1940
Referring Physician: XYZ-2: Doctorly, Sam
Specimen Received:
Body biopsy""")
val, ranked = m._name_dob_from_lines(r017)
print("  017 ->", val)
chk("referring physician is never returned as the patient", not val or val[1].lower() != "doctorly")
hdr = [c for c in m._header_name_candidates(r017)]
chk("header fallback has no physician candidate", all(last.lower() != "doctorly" for (f, last), s, w in hdr))
# Normal report 016: patient picked, physician not a candidate
r016 = L("""a Sun Clinical Laboratories
1234 Example Ave., Lake View, CA, 9
|PATHOLOGY REPORT- EGD
Patient: Testa, Marisol
Gender: Female
Birth Date: 06/06/1976
Referring Physician: XYZ-2: Doctorly, Sam""")
val, ranked = m._name_dob_from_lines(r016)
print("  016 ->", val)
chk("normal report still reads the patient", val and val[1] == "Testa" and val[2] == "06/06/1976")
# Header-only case (no 'Patient' word read) with patient first, physician later on the same line
rh = L("""Sun Clinical Laboratories
Testa, Marisol   Referring Physician: Doctorly, Sam
Birth Date: 06/06/1976""")
hdr = m._header_name_candidates(rh)
chk("patient before the physician label on the same line is kept", any(last == "Testa" for (f, last), s, w in hdr) and all(last.lower() != "doctorly" for (f, last), s, w in hdr))
# A referral copy: "REFERRED" (or "ORDERING", …) printed right after the name is not
# part of the first name (a despeckled read gave the search "…, Marisol Referred").
rr = L("""Sun Clinical Laboratories
TESTA, MARISOL REFERRED BY CLINIC
DOB: 06/06/1976""")
val, ranked = m._name_dob_from_lines(rr)
chk(f"header word after the name is not part of it ({val})",
    val and val[0] == "MARISOL" and val[1] == "TESTA" and val[2] == "06/06/1976")
# A blood test form (12-22): the DOB is under "AGE SEX CHART NO. SAMPLE NO.", the word DOB is
# garbled, and "…LAKE CT  DATE" (street + heading) looked like a garbled "Birth Date".
def form(dob_row, heading="vos By AGE _SEX __CHART No SAMPLE NO oe LAKE CLINIC", ranges=True):
    return L(f"""SUN CLINICAL LABORATORIES REFERRED BY
{heading}
{dob_row}
LAKE VIEW, CA 90000
p TESTA, MARISOL
A , COURIER
1315 LAKE CT DATE DATE TIME ACCOUNT NO.
. (555)555-0100 06/02/26 06/02/26
RESULTS REFERENCE""" + ("\nCALCIUM 10.1 8.4-10.2 MG/DL\nCREATININE 0.6 0.5-1.1 MG/DL" if ranges else ""))
val, ranked = m._name_dob_from_lines(form("06/11/50 260000001 100 LAKE AVE., STE. 101"))
chk(f"blood test form: DOB from under AGE / SEX / CHART NO, not the collection date ({val})",
    val and val[1] == "TESTA" and val[2] == "06/11/1950")
val, ranked = m._name_dob_from_lines(form("260000001 100 LAKE AVE.", ": 06/11/50 DOB, By AGE__SEX CHART NO. | SAMPLE NO."))
chk("…printed on the heading's own line, before the word DOB", val and val[2] == "06/11/1950")
val, ranked = m._name_dob_from_lines(form("06/11/28 260000001"))
chk("…two-digit year that would be in the future: 19xx", val and val[2] == "06/11/1928")
val, ranked = m._name_dob_from_lines(form("260000001 100 LAKE AVE."))
chk(f"…DOB not readable: none given, never the collection date ({val})", not val)
val, ranked = m._name_dob_from_lines(L("""Sun Clinical Laboratories
Patient: Testa, Marisol
't Date: 06/06/1976
Procedure Date: 11/10/2026"""))
val, ranked = m._name_dob_from_lines(L("""avs gettte, SUN REFERRED BY
vos By AGE _SEX __CHART No SAMPLE NO
06/11/50 260000001
p TESTA, MARISOL"""))
chk(f"the lab's logo read as 'avs gettte, SUN' is not the patient ({val})",
    val and val[1] == "TESTA" and val[2] == "06/11/1950")
val, ranked = m._name_dob_from_lines(L("""Sun Clinical Laboratories
Patient: Testa, Marisol
't Date: 06/06/1976
Procedure Date: 11/10/2026"""))
chk("a garbled 'Birth Date' label still gives the DOB", val and val[2] == "06/06/1976")
print("\nALL PASS" if ok else "\nSOME FAILED")
