"""Run every test against app/medical_records_uploader.py.  Usage:  python tests/run_all.py"""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
failed = []
for name in sorted(os.listdir(here)):
    if not (name.startswith("test_") and name.endswith(".py")):
        continue
    out = subprocess.run([sys.executable, "-I", os.path.join(here, name)], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=600)
    text = out.stdout + out.stderr
    bad = out.returncode != 0 or "FAIL" in text or "Traceback" in text
    passes = text.count("PASS")
    print(f"{'FAIL' if bad else 'ok  '}  {name}  ({passes} checks passed)")
    if bad:
        failed.append(name)
        print("\n".join("      " + l for l in text.splitlines() if "FAIL" in l or "Error" in l)[:2000])
# Replay of saved real reports (app/ocr_replay, local only). Prints only the
# summary here; run tests/replay_ocr.py for the file-by-file list.
replay_dir = os.path.join(here, "..", "app", "ocr_replay")
if os.path.isdir(replay_dir) and any(f.endswith(".json") for f in os.listdir(replay_dir)):
    out = subprocess.run([sys.executable, "-I", os.path.join(here, "replay_ocr.py")], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=900)
    summary = (out.stdout.strip().splitlines() or ["(no output)"])[-1]
    print(f"{'FAIL' if out.returncode else 'ok  '}  replay_ocr.py  {summary}")
    if out.returncode:
        failed.append("replay_ocr.py")
        print("      a saved report now reads differently from what worked: run tests/replay_ocr.py")
print("\nALL TESTS PASS" if not failed else f"\n{len(failed)} test file(s) failed: {', '.join(failed)}")
sys.exit(1 if failed else 0)
