"""Privacy guard: the center's details in site.json are found wherever they appear, and nothing else is."""
import os, sys, json, tempfile, importlib.util
here = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("guard", os.path.join(here, "privacy_guard.py"))
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

# Made-up site details
site = {"sis_url": "https://w09.siscomplete.cloud/brightcenterx/",
        "ordering_physicians": ["Doctorly, Sam", "Healwell, Ann Marie"],
        "private_words": ["Maple Grove", "BCX"]}
pats = g.patterns(site)
def kinds(text): return [k for _, k in g.scan_text(text, pats)]

check("full web address found", "SIS web address" in kinds("url = 'https://w09.siscomplete.cloud/brightcenterx/'"))
check("account name found on its own, any case", "SIS account name" in kinds("login for BrightCenterX staff"))
check("account name inside a longer word is not a match", kinds("brightcenterxyz") == [])
check("physician 'Last, First' found", kinds("Referring: Doctorly, Sam") == ["ordering physician #1"])
check("physician 'First Last' found", kinds("Dr. Sam Doctorly signed") == ["ordering physician #1"])
check("physician as a code tuple found", kinds('    ("doctorly", "sam"),') == ["ordering physician #1"])
check("physician with a middle name: first given name is enough", kinds("Healwell, Ann") == ["ordering physician #2"])
check("surname alone is NOT flagged (common surnames stay usable)", kinds("Sam Smith and Mr Doctorly") == [])
check("private words found, whole words only", kinds("1 Main St, Maple Grove") == ["private word #1"]
      and kinds("BCX-2: Doctorly") == ["private word #2"] and kinds("ABCXY") == [])
check("made-up stand-ins pass", kinds('Referring Physician: XYZ-2: Testa, Marisol\nhttps://example.siscomplete.cloud/yourcenter/') == [])
check("line numbers point at the right line", g.scan_text("ok\nok\nDoctorly, Sam", pats) == [(3, "ordering physician #1")])
check("short or empty values are ignored safely", g.patterns({"ordering_physicians": ["X, Y", "no comma", 7], "private_words": ["ab", ""]}) == [])

# A commit message is checked the same way
tmp = tempfile.mkdtemp(prefix="guard_")
msg = os.path.join(tmp, "MSG"); open(msg, "w", encoding="utf-8").write("Fix name for Doctorly, Sam\n")
saved_site = g.SITE
g.SITE = os.path.join(tmp, "site.json"); json.dump(site, open(g.SITE, "w"))
import io, contextlib
out = io.StringIO()
with contextlib.redirect_stdout(out): code = g.main(["--message", msg])
check("commit message with a physician's name -> blocked, value not printed",
      code == 1 and "commit message line 1: ordering physician #1" in out.getvalue() and "Doctorly" not in out.getvalue())
g.SITE = os.path.join(tmp, "missing.json")
with contextlib.redirect_stdout(io.StringIO()): code = g.main([])
check("no site.json on this computer -> nothing to check, not a failure", code == 0)
g.SITE = saved_site

# The real check: every tracked file against this computer's site.json
out = io.StringIO()
with contextlib.redirect_stdout(out): code = g.main([])
check("repository is clean against this computer's site.json", code == 0)
print("  " + out.getvalue().strip().splitlines()[-1])
print("\nALL PASS" if ok else "\nSOME FAILED")
