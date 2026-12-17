"""End to end with the real Tesseract and Poppler: made-up facesheets are written as
PDFs, then read by extract_mrn_from_pdf (render, top half first, whole page when
needed). The replay tests use recorded readings; this one runs the real tools.
Skipped (passes, with a note) when Tesseract or Poppler isn't installed."""
import os, sys, types, tempfile, shutil, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
spec = importlib.util.spec_from_file_location("u", os.path.join(APP, "medical_records_uploader.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
P = sys.modules["uploader.poppler"]

ok = True
def check(name, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + name)
    ok = ok and bool(cond)

U = m.MedicalRecordsUploader
u = U.__new__(U)
u.logs = []; u.log = u.logs.append
u.tesseract_entry = types.SimpleNamespace(get=lambda: "")
u.mode = types.SimpleNamespace(get=lambda: "Records")
tess = u._find_tesseract()
found = P.installed(os.path.join(APP, "poppler"))      # [(version, bin folder)], newest first
poppler = found[0][1] if found else None
if not tess or not poppler:
    print(f"SKIP: Tesseract {'found' if tess else 'missing'}, Poppler {'found' if poppler else 'missing'}")
    print("\nALL PASS")
    sys.exit(0)
u._tesseract_cmd, u._poppler_bin = tess, poppler

from PIL import Image, ImageDraw, ImageFont, JpegImagePlugin  # noqa: F401 (PDF pages are saved as JPEG)
font = ImageFont.truetype("arial.ttf", 34)
work = tempfile.mkdtemp(prefix="realocr_")

def facesheet(name, lines, low=False):
    """A made-up facesheet; with low=True its patient lines sit in the bottom half."""
    im = Image.new("L", (1700, 2200), 255)
    d = ImageDraw.Draw(im)
    y = 1250 if low else 150
    d.text((120, 80), "Facesheet", font=font, fill=0)
    for i, t in enumerate(lines):
        d.text((120, y + i * 70), t, font=font, fill=0)
    path = os.path.join(work, name)
    im.save(path, resolution=200)
    return path

usual = facesheet("scan_001.pdf", [
    "Patient Demographics", "Patient",
    "Name: TESTER, ANNA M. Sex: Female MRN: 70123",
    "DOB: 03/04/1955   Ethnicity: Unknown   Religion: None",
    "Marital Status: Single   Pronouns: she/her", "Case Information",
    "Date of Service: 12/01/2026"])
low = facesheet("scan_004.pdf", [
    "Patient Demographics", "Patient",
    "Name: SAMPLE, BEN Sex: Male MRN: 70456",
    "DOB: 07/08/1960", "Case Information", "Date of Service: 11/30/2026"], low=True)

try:
    got = u.extract_mrn_from_pdf(usual)
    check(f"usual facesheet: MRN read ({got})", got == "70123")
    check(f"…date of service ({u._extract_date_of_service()})", u._extract_date_of_service() == "12/01/2026")
    check(f"…DOB, for the SIS cross-check ({u._structured_dob})", u._structured_dob == "03/04/1955")
    check(f"…name, for finding the MRN by name ({u._structured_name})",
          u._structured_name == ("TESTER", "ANNA M"))

    got = u.extract_mrn_from_pdf(low)
    check(f"MRN in the bottom half: the whole page is read too ({got})", got == "70456")
    check(f"…and its date ({u._extract_date_of_service()})", u._extract_date_of_service() == "11/30/2026")

    # The question box's picture of the scan's top (MRN, name and dates).
    import tkinter as tk
    root = tk.Tk(); root.withdraw()
    u.root = root
    pv = u._scan_preview(usual)
    check(f"picture for the question box: top of the page, 740 wide ({pv and (pv.width(), pv.height())})",
          pv is not None and pv.width() == 740 and 300 < pv.height() < 500)
    check("no picture for a file that isn't there (the box opens without one)",
          u._scan_preview(os.path.join(work, "missing.pdf")) is None)
    shown = []
    def look_then_skip():
        box = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][0]
        shown.extend(w for w in box.winfo_children() if isinstance(w, tk.Label) and w.cget("image"))
        box.destroy()
    root.after(800, look_then_skip)
    answer = u._ask_mrn_manually("scan_001.pdf", "raw text", full_path=usual)
    check("the MRN question box shows the picture", answer is None and len(shown) == 1)
    root.after(800, look_then_skip); shown.clear()
    u._ask_search_string_manually("scan_004.pdf", "raw text", full_path=low)
    check("the Pathology name/DOB question box shows it too", len(shown) == 1)

    # A short screen (1366x768 laptop): the picture shrinks, the buttons stay on screen.
    root.winfo_screenheight = lambda: 768
    fit = {}
    def measure_then_skip():
        box = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][0]
        box.update()
        pics = [w for w in box.winfo_children() if isinstance(w, tk.Label) and w.cget("image")]
        frames = [w for w in box.winfo_children() if isinstance(w, tk.Frame) or w.winfo_class() == "TFrame"]
        buttons = frames[-1]
        fit.update(box_h=box.winfo_height(), buttons_bottom=buttons.winfo_y() + buttons.winfo_height(),
                   buttons_h=buttons.winfo_height(), pic_h=pics[0].winfo_height() if pics else 0)
        box.destroy()
    root.after(800, measure_then_skip)
    u._ask_mrn_manually("scan_001.pdf", "raw text", full_path=usual)
    check(f"short screen: smaller picture, OK/Skip/Stop fully inside the box ({fit})",
          0 < fit["pic_h"] < 402 and fit["buttons_h"] > 20 and fit["buttons_bottom"] <= fit["box_h"])
    root.destroy()
finally:
    shutil.rmtree(work, ignore_errors=True)
print("\nALL PASS" if ok else "\nSOME FAILED")
