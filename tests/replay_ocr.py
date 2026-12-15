"""OCR replay: re-read every saved report (app/data/ocr_replay/*.json) with the
current code, using the recorded Tesseract output (no images, no Tesseract).

    python tests/replay_ocr.py            summary + every file whose result changed
    python tests/replay_ocr.py --all      also list unchanged files

For each file, the read now is compared with what the OCR read when it was
saved, and with what finally found the patient ("worked"):
  fixed      was wrong, now matches what worked
  broke      was right, now differs from what worked   (exit code 1)
  changed    differs from before, and neither matches what worked
  same       unchanged
  partial    the code now asks for OCR that was never recorded (crop or
             settings changed), so this file cannot be judged by replay
The data is patient data: it stays on this computer (git-ignored)."""
import os, sys, json, re, glob, importlib.util

here = os.path.dirname(os.path.abspath(__file__))
args = [a for a in sys.argv[1:] if not a.startswith("--")]
SCRIPT = args[0] if args else os.path.join(here, "..", "app", "medical_records_uploader.py")
FOLDER = args[1] if len(args) > 1 else os.path.join(os.path.dirname(SCRIPT), "data", "ocr_replay")
SHOW_ALL = "--all" in sys.argv
sys.stdout.reconfigure(encoding="utf-8")

spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


def norm(value):
    """Compare searches loosely: letters and digits only ('Shen, Hongg' == 'SHEN, HONG G')."""
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def replay(record):
    u = m.MedicalRecordsUploader.__new__(m.MedicalRecordsUploader)
    u.logs = []; u.log = u.logs.append
    u.tesseract_entry = type("E", (), {"get": lambda self: ""})()
    tape = json.loads(json.dumps(record["tape"]))
    u._ocr_replay = {"pages": tape["pages"], "ocr": tape["ocr"], "misses": 0}
    fake = os.path.join(FOLDER, record["file"])
    if record["mode"] == "Records":
        result = u.extract_mrn_from_pdf(fake)
        date = u._extract_date_of_service()
    else:
        result = u._pathology_search_from_pdf(fake)
        date = u._extract_date_collected()
    return result, date, u._ocr_replay["misses"]


def judge(before, now, worked):
    if norm(now) == norm(before):
        return "same"
    if worked and norm(now) == norm(worked):
        return "fixed"
    if worked and norm(before) == norm(worked):
        return "broke"
    return "changed"


def main():
    files = sorted(glob.glob(os.path.join(FOLDER, "*.json")))
    if not files:
        print(f"No saved reports in {FOLDER} yet. They are saved after each successful upload.")
        return 0
    counts, shown = {}, []
    for path in files:
        try:
            record = json.load(open(path, encoding="utf-8"))
            now, now_date, misses = replay(record)
        except Exception as exc:
            counts["error"] = counts.get("error", 0) + 1
            shown.append(f"ERROR    {os.path.basename(path)}: {exc}")
            continue
        verdict = judge(record.get("read"), now, record.get("worked"))
        date_note = ""
        if (now_date or "") != (record.get("read_date") or ""):
            date_note = f"   date {record.get('read_date') or '-'} -> {now_date or '-'}"
            if verdict == "same":
                verdict = "changed"
        if misses and verdict != "same":
            verdict = "partial"
        counts[verdict] = counts.get(verdict, 0) + 1
        if verdict != "same" or SHOW_ALL:
            shown.append(f"{verdict:8} {record['mode']:9} {record['file']}: "
                         f"before {record.get('read') or '-'} | now {now or '-'} | "
                         f"worked {record.get('worked') or '-'}{date_note}")
    for line in shown:
        print(line)
    order = ["same", "fixed", "changed", "partial", "broke", "error"]
    print(f"\nReplayed {len(files)} saved report(s): "
          + ", ".join(f"{counts[k]} {k}" for k in order if counts.get(k)))
    return 1 if counts.get("broke") or counts.get("error") else 0


if __name__ == "__main__":
    sys.exit(main())
