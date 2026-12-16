"""The MRN box takes an MRN typed with spaces or dashes, or pasted with its label.
Made-up numbers only."""
import os, sys, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
clean = m.MedicalRecordsUploader._clean_typed_mrn
ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)
for typed in ("12345", " 12345 ", "12 345", "12-345", "MRN: 12345", "mrn 12345", "#12345"):
    check(f"{typed!r} is taken as 12345", clean(typed) == "12345")
for typed in ("1234", "123456", "12345 01/02/1990", "abc", ""):
    check(f"{typed!r} is left as typed (the 'not 5 digits' question still comes up)",
          clean(typed) == typed.strip())

# The Pathology search box: the date written as SIS's search wants it
cs = m.MedicalRecordsUploader._clean_typed_search
for typed, want in (("Doe, Jane 1/2/1990", "Doe, Jane 01/02/1990"),
                    ("Doe, Jane  01-02-1990", "Doe, Jane 01/02/1990"),
                    ("Doe, Jane 12.31.1990", "Doe, Jane 12/31/1990"),
                    ("Doe, Jane 01/02/1990", "Doe, Jane 01/02/1990"),
                    ("Doe, Jane 1/2/90", "Doe, Jane 1/2/90"),
                    ("Doe, Jane 13/45/1990", "Doe, Jane 13/45/1990"),
                    ("123456", "123456"), ("", "")):
    check(f"search {typed!r} -> {want!r}", cs(typed) == want)

# The SIS address in Settings: https:// added when it was left out
fu = m.MedicalRecordsUploader._full_url
for typed, want in (("sis.example.test/home", "https://sis.example.test/home"),
                    (" sis.example.test:8443/x ", "https://sis.example.test:8443/x"),
                    ("//sis.example.test", "https://sis.example.test"),
                    ("https://sis.example.test", "https://sis.example.test"),
                    ("HTTP://sis.example.test", "HTTP://sis.example.test"),
                    ("about:blank", "about:blank"), ("", "")):
    check(f"address {typed!r} -> {want!r}", fu(typed) == want)
print("\nALL PASS" if ok else "\nSOME FAILED")
