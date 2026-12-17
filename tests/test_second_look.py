"""A scan the first read finds nothing on gets a second, despeckled read before
anyone is asked. A scan the first read handles never gets one."""
import os, sys, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

def make(first, second):
    """first / second: the lines the normal and the despeckled read return (made-up text)."""
    u = U.__new__(U)
    u.logs = []; u.log = u.logs.append
    u._ocr_tape = None; u._ocr_tapes = {}; u._ocr_reads = {}; u._ocr_stories = {}
    u.reads = []
    def read(pdf, max_pages, gray=False, despeckle=False, top=None):
        # (a facesheet's first look is its top half; these made-up lines have no
        # Date of Service, so the whole page is always read after it)
        u.reads.append("despeckle" if despeckle else "top" if top else "normal")
        return [{"text": t, "words": []} for t in (second if despeckle else first)]
    u._read_pdf_lines = read
    u._reread_collected_date = lambda p: None
    return u

# Records
u = make(["Name: Test Patient  Sex: Female"], ["Name: Test Patient  Sex: Female  MRN: 70001"])
mrn = u.extract_mrn_from_pdf("x.pdf")
check("Records: no MRN on the first read -> second, despeckled read finds it",
      mrn == "70001" and u.reads == ["top", "normal", "despeckle"]
      and any("second, despeckled read" in l for l in u.logs))
u = make(["Name: Test Patient  MRN: 70002"], ["MRN: 99999"])
check("Records: MRN on the first read -> no second read",
      u.extract_mrn_from_pdf("x.pdf") == "70002" and u.reads == ["top", "normal"])
u = make(["Name: Test Patient"], ["Name: Test Patient"])
check("Records: nothing on either read -> None (you're asked), not a guess",
      u.extract_mrn_from_pdf("x.pdf") is None and u.reads == ["top", "normal", "despeckle"])
u = make([], ["MRN: 70003"])
check("Records: a blank first read also gets the second look",
      u.extract_mrn_from_pdf("x.pdf") == "70003")

# Pathology
u = make(["Specimen: skin"], ["Patient ID: 4455667", "Specimen: skin"])
check("Pathology: no ID or name on the first read -> second read finds the ID",
      u._pathology_search_from_pdf("x.pdf") == "4455667" and u.reads == ["normal", "despeckle"])
u = make(["Patient ID: 4455668"], ["Patient ID: 1111111"])
check("Pathology: ID on the first read -> no second read",
      u._pathology_search_from_pdf("x.pdf") == "4455668" and u.reads == ["normal"])

print("\nALL PASS" if ok else "\nSOME FAILED")
sys.exit(0 if ok else 1)
