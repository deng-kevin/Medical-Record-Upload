"""The program's own Poppler: unpacked from Setup/Release-*.zip into app/poppler,
updated when a newer zip is put in Setup, and used for every page."""
import os, sys, time, types, zipfile, tempfile, threading, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
P = sys.modules["uploader.poppler"]
sys.excepthook = sys.__excepthook__   # print errors here, not in a message box

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

def fake_zip(folder, version, extra=None):
    """A made-up Poppler zip with the same layout as the real ones."""
    path = os.path.join(folder, f"Release-{version}-0.zip")
    with zipfile.ZipFile(path, "w") as z:
        for exe in ("pdftoppm.exe", "pdfinfo.exe"):
            z.writestr(f"poppler-{version}/Library/bin/{exe}", "fake")
        if extra:
            z.writestr(extra, "x")
    return path

check("version from a folder name", P._version("poppler-26.09.0") == (26, 9, 0))
check("version from a zip name", P._version("Release-26.09.0-0.zip") == (26, 9, 0))
check("10.x is newer than 9.x (numbers, not text)", P._version("Release-10.01.0-0.zip") > P._version("Release-9.12.0-0.zip"))

real_works = P._works
P._works = lambda bin_dir: True          # the made-up zips have no real programs
work = tempfile.mkdtemp(prefix="poppler_")
setup, pdir = os.path.join(work, "Setup"), os.path.join(work, "poppler")
os.makedirs(setup)
notes = []
log = notes.append

fake_zip(setup, "25.12.0")
got = P.ensure_poppler(pdir, setup, log)
check("first start: Setup's zip is unpacked into app/poppler",
      got == os.path.join(pdir, "poppler-25.12.0", "Library", "bin"))
check("first start: the log says so", any("Setting up Poppler 25.12.0" in n for n in notes)
      and any("Poppler 25.12.0 is ready" in n for n in notes))
check("no temporary folder left behind", os.listdir(pdir) == ["poppler-25.12.0"])

notes.clear()
check("next start: the unpacked copy is used, not unpacked again",
      P.ensure_poppler(pdir, setup, log) == got and notes == [])

fake_zip(setup, "26.09.0")
got = P.ensure_poppler(pdir, setup, log)
check("newer zip in Setup: it is unpacked and used",
      got == os.path.join(pdir, "poppler-26.09.0", "Library", "bin"))
check("newer zip in Setup: the older copy is removed", os.listdir(pdir) == ["poppler-26.09.0"])

os.makedirs(os.path.join(pdir, ".unpacking", "poppler-99.01.0", "Library", "bin"))
notes.clear()
check("a half-unpacked copy (program closed part-way) is never used",
      P.ensure_poppler(pdir, setup, log) == got and notes == [])

bad = os.path.join(work, "BadSetup"); os.makedirs(bad)
fake_zip(bad, "27.01.0", extra="../../escaped.txt")
notes.clear()
got2 = P.ensure_poppler(pdir, bad, log)
check("a zip with a path leading outside app/poppler is refused",
      any("unsafe path" in n for n in notes) and not os.path.exists(os.path.join(work, "escaped.txt")))
check("... and the copy already there is still used", got2 == got)

notes.clear()
P._works = lambda bin_dir: False
real_which = P.shutil.which
P.shutil.which = lambda name: None
check("no working copy and none on the PATH: None", P.ensure_poppler(os.path.join(work, "none"),
                                                                 os.path.join(work, "none"), log) is None)
check("... and the log says how to fix it", any("Poppler is missing" in n and "Setup" in n for n in notes))
P.shutil.which = real_which
P._works = real_works

# Startup sets Poppler up in the background and keeps the folder for reading
U = m.MedicalRecordsUploader
real_ensure = P.ensure_poppler
P.ensure_poppler = lambda log=None: (time.sleep(0.2), r"C:\own\bin")[1]
s = U.__new__(U); s.log = lambda msg: None
t = time.time(); s._start_poppler_setup(); took = time.time() - t
check("startup doesn't wait for Poppler (the window shows at once)", took < 0.1)
check("startup: the program's own Poppler is found and kept",
      s._poppler_ready.wait(5) and s._poppler_bin == r"C:\own\bin")
P.ensure_poppler = real_ensure

# Every page is read with the program's own copy (and the replay record is unchanged)
u = U.__new__(U)
seen = []
real_convert = m.pdf2image.convert_from_path
m.pdf2image.convert_from_path = lambda path, **kw: seen.append(kw) or []
u._poppler_ready = threading.Event()
u._poppler_bin = r"C:\somewhere\poppler-26.09.0\Library\bin"
u._ocr_tape = {"pages": [], "ocr": []}
threading.Timer(0.3, u._poppler_ready.set).start()
t = time.time(); u._pdf_pages("x.pdf", dpi=300)
check("reading a scan waits until Poppler is set up", time.time() - t >= 0.25)
check("pages are made with the program's own Poppler", seen and seen[0].get("poppler_path") == u._poppler_bin)
check("the OCR replay record is the same as before (no Poppler folder in it)",
      u._ocr_tape["pages"][0]["kw"] == {"dpi": 300})
v = U.__new__(U); seen.clear()
v._pdf_pages("x.pdf", dpi=300)
check("without a copy of its own: the PATH's Poppler, as before", seen == [{"dpi": 300}])
seen.clear(); u._ocr_tape = {"pages": [], "ocr": []}
u._pdf_pages("x.pdf", gray=True, dpi=300)
check("Pathology pages are rendered straight to gray", seen and seen[0].get("grayscale") is True)
check("…and the replay record is still the same (no gray in it)", u._ocr_tape["pages"][0]["kw"] == {"dpi": 300})
seen.clear(); u._pdf_pages("x.pdf", dpi=300)
check("Records pages stay in color", seen and "grayscale" not in seen[0])
m.pdf2image.convert_from_path = real_convert

# The real zip in Setup/: unpacks, starts, and turns a PDF page into a picture
zips = P.bundled()
if zips:
    from PIL import Image
    Image.init()                  # load every image writer (the PDF one uses JPEG)
    real_dir = os.path.join(work, "real")
    bin_dir = P.ensure_poppler(real_dir, P.SETUP_DIR)
    check(f"Setup's {os.path.basename(zips[0][1])} unpacks and pdftoppm starts",
          bin_dir and P._works(bin_dir))
    pdf = os.path.join(work, "page.pdf")
    Image.new("RGB", (850, 1100), "white").save(pdf, resolution=100)
    pages = m.pdf2image.convert_from_path(pdf, dpi=300, poppler_path=bin_dir)
    check("it renders a PDF page at 300 dpi", len(pages) == 1 and pages[0].size == (2550, 3300))
    from PIL import ImageDraw
    page = Image.new("L", (850, 1100), 255); d = ImageDraw.Draw(page)
    for y in range(40, 1100, 30): d.text((40, y), "Collected 01/02/2026  DOB 03/04/1950", fill=y % 200)
    gray_pdf = os.path.join(work, "gray.pdf"); page.save(gray_pdf, resolution=100)
    a = m.pdf2image.convert_from_path(gray_pdf, dpi=300, poppler_path=bin_dir)[0].convert("L")
    b = m.pdf2image.convert_from_path(gray_pdf, dpi=300, poppler_path=bin_dir, grayscale=True)[0]
    check("a gray scan rendered straight to gray is pixel-for-pixel the color render made gray",
          a.tobytes() == b.tobytes())
else:
    print("SKIP no Poppler zip in Setup/")

import shutil; shutil.rmtree(work, ignore_errors=True)
print("\nALL PASS" if ok else "\nSOME FAILED")
