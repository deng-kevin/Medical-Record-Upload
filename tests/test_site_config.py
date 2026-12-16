"""This center's details (SIS address, ordering physicians) come from app/data/site.json, never the code."""
import os, sys, re, json, glob, types, tempfile, subprocess, importlib.util
here = os.path.dirname(os.path.abspath(__file__))
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
import uploader.local_config as lc

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

# Reading the file
tmp = tempfile.mkdtemp(prefix="siteconf_")
missing = os.path.join(tmp, "none.json")
check("missing file -> empty values, 'missing'", lc.load_site(missing) == ({}, "missing"))
bad = os.path.join(tmp, "bad.json"); open(bad, "w").write("{not json")
data, problem = lc.load_site(bad)
check("broken file -> empty values and a reason, no crash", data == {} and problem.startswith("could not be read"))
lst = os.path.join(tmp, "list.json"); open(lst, "w").write("[1, 2]")
check("not an object -> reported", lc.load_site(lst)[1] == "could not be read (not a JSON object)")
good = os.path.join(tmp, "good.json")
json.dump({"sis_url": "https://example.test/c/", "ordering_physicians": ["Doctorly, Sam"]}, open(good, "w"))
check("good file is read", lc.load_site(good) == ({"sis_url": "https://example.test/c/",
                                                    "ordering_physicians": ["Doctorly, Sam"]}, None))

# Names are compared the way a name read from a report is
pairs = lc.physician_pairs(["Doctorly, Sam", "  O'Healwell ,  Ann Marie ", "no comma", 7, ", Empty"])
check("'Last, First' -> lower-case first words, punctuation dropped; bad entries ignored",
      pairs == {("doctorly", "sam"), ("ohealwell", "ann")})
check("example file parses and has the documented keys",
      set(json.load(open(os.path.join(os.path.dirname(SCRIPT), "site.example.json"), encoding="utf-8"))) == {"sis_url", "ordering_physicians", "private_words"})

# A listed doctor is not taken as the patient; the same name is a patient when not listed
r = sys.modules["uploader.reading"]
saved = r._ORDERING_PHYSICIANS
r._ORDERING_PHYSICIANS = {("doctorly", "sam")}
check("listed ordering physician is not a patient name", r._is_ordering_physician("Sam", "Doctorly"))
r._ORDERING_PHYSICIANS = set()
check("same name, not listed -> can be a patient", not r._is_ordering_physician("Sam", "Doctorly"))
r._ORDERING_PHYSICIANS = saved

# No web address in the program's code
app_dir = os.path.dirname(os.path.abspath(SCRIPT))       # works without git (e.g. an unzipped release)
code = glob.glob(os.path.join(app_dir, "*.py")) + glob.glob(os.path.join(app_dir, "uploader", "*.py"))
urls = [f for f in code if re.search(r"https?://[a-z0-9-]+(\.[a-z0-9-]+)+", open(f, encoding="utf-8").read())]
check("no web address written in the program's code", code and not urls)

# Blank URL: a clear message, Chrome is not started
u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
u.logs = []; u.log = u.logs.append
u.url_entry = types.SimpleNamespace(get=lambda: "  ")
u.driver = None
started, warned = [], []
m.webdriver.Chrome = lambda options=None: started.append(1)
m.messagebox.showwarning = lambda *a, **k: warned.append(a)
u.open_browser()
check("blank SIS URL -> told to fill it in, Chrome not opened",
      not started and warned and any("No SIS Complete URL" in l for l in u.logs))
print("\nALL PASS" if ok else "\nSOME FAILED")
