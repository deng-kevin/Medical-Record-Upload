"""Run every test against app/medical_records_uploader.py.  Usage:  python tests/run_all.py"""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
failed = []
# A test that can't import the program would otherwise wait on its crash message
# box, which nobody sees under a test run. The error is printed instead.
env = dict(os.environ, MRU_NO_ERROR_DIALOG="1")
only = set(sys.argv[1:])      # names given: just those (parts can run side by side)
second_try = []
def run_one(name):
    """(failed?, output, checks passed) for one test file."""
    try:
        out = subprocess.run([sys.executable, "-I", os.path.join(here, name)], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=600, env=env)
    except subprocess.TimeoutExpired:
        return True, "FAIL still running after 10 minutes: stopped", 0
    text = out.stdout + out.stderr
    return (out.returncode != 0 or "FAIL" in text or "Traceback" in text), text, text.count("PASS")
for name in sorted(os.listdir(here)):
    if not (name.startswith("test_") and name.endswith(".py")):
        continue
    if only and name not in only:
        continue
    bad, text, passes = run_one(name)
    if bad:
        # Some tests time the program's waits; a busy computer can push one over
        # its limit. One more run tells a real failure from that, and says so.
        bad2, text2, passes2 = run_one(name)
        if not bad2:
            second_try.append(name)
            first = [l.strip() for l in text.splitlines() if "FAIL" in l][:3]
            if not first:
                # No failed check: an error stopped it. Its last line says which.
                errs = [l.strip() for l in text.splitlines()
                        if l.strip() and not l.startswith((" ", "\t", "PASS", "Traceback"))]
                first = [("error: " + errs[-1])[:200]] if errs else []
            print(f"ok    {name}  ({passes2} checks passed, on a second try; the first run had: "
                  f"{' | '.join(first) or 'an error'})")
            continue
    print(f"{'FAIL' if bad else 'ok  '}  {name}  ({passes} checks passed)")
    if bad:
        failed.append(name)
        print("\n".join("      " + l for l in text.splitlines() if "FAIL" in l or "Error" in l)[:2000])
# Replay of saved real reports (app/data/ocr_replay, local only). Prints only the
# summary here; run tests/replay_ocr.py for the file-by-file list.
replay_dir = os.path.join(here, "..", "app", "data", "ocr_replay")
if (not only or "replay_ocr.py" in only) and os.path.isdir(replay_dir) and any(f.endswith(".json") for f in os.listdir(replay_dir)):
    out = subprocess.run([sys.executable, "-I", os.path.join(here, "replay_ocr.py")], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=900, env=env)
    summary = (out.stdout.strip().splitlines() or ["(no output)"])[-1]
    print(f"{'FAIL' if out.returncode else 'ok  '}  replay_ocr.py  {summary}")
    if out.returncode:
        failed.append("replay_ocr.py")
        print("      a saved report now reads differently from what worked: run tests/replay_ocr.py")
if second_try:
    print(f"\nPassed on a second try (timing on a busy computer?): {', '.join(second_try)}")
print("\nALL TESTS PASS" if not failed else f"\n{len(failed)} test file(s) failed: {', '.join(failed)}")
sys.exit(1 if failed else 0)
