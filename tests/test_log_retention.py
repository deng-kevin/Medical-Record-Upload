"""Log files: opening and closing the program never pushes out the log of a real
run. Logs that recorded no work are deleted; the 3 newest run logs are kept."""
import os, sys, tempfile, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
trim_logs = sys.modules["uploader.app"].trim_logs

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

d = tempfile.mkdtemp(prefix="logs_")
def write(name, text):
    with open(os.path.join(d, name), "w", encoding="utf-8") as f:
        f.write(text)
QUIET = "[10:00:00.000] Medical Records Upload is ready.\n"
RUN = QUIET + "[10:01:00.000] ▌ RUN 1  ·  Pathology  ·  Scan  ·  3 file(s)\n"
CHECK = QUIET + "[10:01:00.000] ▌ CHECK FILES  ·  Records  ·  Scan\n"

write("upload_log_20261210_090000.txt", RUN)      # oldest run
write("upload_log_20261211_090000.txt", CHECK)
write("upload_log_20261212_090000.txt", RUN)
write("upload_log_20261213_090000.txt", RUN)      # newest run
for day in range(14, 19):                         # five starts with no run since
    write(f"upload_log_202612{day}_090000.txt", QUIET)
write("notes.txt", "not a log")
trim_logs(d)
left = sorted(os.listdir(d))
check("starts without a run don't push out run logs",
      left == ["notes.txt", "upload_log_20261211_090000.txt", "upload_log_20261212_090000.txt",
               "upload_log_20261213_090000.txt"])
check("logs that recorded no work are deleted", not any(f.startswith("upload_log_202612") and f[17:19] in ("14", "15", "16", "17", "18") for f in left))
check("a Check Files log counts as work", "upload_log_20261211_090000.txt" in left)
check("only the 3 most recent days with work are kept", "upload_log_20261210_090000.txt" not in left)
check("other files in the folder are left alone", "notes.txt" in left)

# Restarting several times in one day must not delete yesterday's run log
d = tempfile.mkdtemp(prefix="logs_days_")
write("upload_log_20261214_090000.txt", RUN)      # yesterday's run
for hhmm in ("0900", "1000", "1100", "1200", "1300"):
    write(f"upload_log_20261215_{hhmm}00.txt", CHECK)   # five starts today with a Check Files
trim_logs(d)
left = sorted(os.listdir(d))
check("five work starts today: yesterday's run log is still kept",
      "upload_log_20261214_090000.txt" in left and len(left) == 6)
for i in range(40):
    write(f"upload_log_20261215_14{i:02d}00.txt", CHECK)
trim_logs(d)
left = sorted(os.listdir(d))
check("at most 30 logs, the newest", len(left) == 30 and left[-1] == "upload_log_20261215_143900.txt")

# A session with no work but an error is kept (the newest such one only).
d = tempfile.mkdtemp(prefix="logs_err_")
ERR = QUIET + "[10:00:05.000] ERROR: Chrome could not start\nTraceback (most recent call last):\n"
write("upload_log_20261216_090000.txt", RUN)
write("upload_log_20261216_100000.txt", ERR)      # an older error session
write("upload_log_20261216_110000.txt", ERR)      # the newest error session
write("upload_log_20261216_120000.txt", QUIET)    # opened and closed after it
trim_logs(d)
left = sorted(os.listdir(d))
check("the newest log with an error is kept even with no work in it; older ones and quiet ones go",
      left == ["upload_log_20261216_090000.txt", "upload_log_20261216_110000.txt"])

trim_logs(tempfile.mkdtemp(prefix="logs_empty_"))
check("an empty logs folder is fine", True)
print("\nALL PASS" if ok else "\nSOME FAILED")
