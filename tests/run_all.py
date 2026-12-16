"""Run every test against app/medical_records_uploader.py.  Usage:  python tests/run_all.py"""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
failed = []
# A test that can't import the program would otherwise wait on its crash message
# box, which nobody sees under a test run. The error is printed instead.
env = dict(os.environ, MRU_NO_ERROR_DIALOG="1")
for name in sorted(os.listdir(here)):
    if not (name.startswith("test_") and name.endswith(".py")):
        continue
    try:
        out = subprocess.run([sys.executable, "-I", os.path.join(here, name)], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=600, env=env)
    except subprocess.TimeoutExpired:
        print(f"FAIL  {name}  (still running after 10 minutes: stopped)")
        failed.append(name)
        continue
    text = out.stdout + out.stderr
    bad = out.returncode != 0 or "FAIL" in text or "Traceback" in text
    passes = text.count("PASS")
    print(f"{'FAIL' if bad else 'ok  '}  {name}  ({passes} checks passed)")
    if bad:
        failed.append(name)
        print("\n".join("      " + l for l in text.splitlines() if "FAIL" in l or "Error" in l)[:2000])
# Replay of saved real reports (app/data/ocr_replay, local only). Prints only the
# summary here; run tests/replay_ocr.py for the file-by-file list.
replay_dir = os.path.join(here, "..", "app", "data", "ocr_replay")
if os.path.isdir(replay_dir) and any(f.endswith(".json") for f in os.listdir(replay_dir)):
    out = subprocess.run([sys.executable, "-I", os.path.join(here, "replay_ocr.py")], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=900, env=env)
    summary = (out.stdout.strip().splitlines() or ["(no output)"])[-1]
    print(f"{'FAIL' if out.returncode else 'ok  '}  replay_ocr.py  {summary}")
    if out.returncode:
        failed.append("replay_ocr.py")
        print("      a saved report now reads differently from what worked: run tests/replay_ocr.py")
print("\nALL TESTS PASS" if not failed else f"\n{len(failed)} test file(s) failed: {', '.join(failed)}")
sys.exit(1 if failed else 0)
