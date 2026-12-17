"""An upload counts only when this file shows in the attachment list (or one more
row of its type appears). On a return visit, an earlier attachment of the same
type must not count as this upload. Reviewed is matched by the whole file name."""
import os, sys, types, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

NEW = r"C:\scans\20991231_004.pdf"
OLD_ROW = "20991230_001.pdf Facesheet + receipt 12/30/2099"
NEW_ROW = "20991231_004.pdf Facesheet + receipt 12/31/2099"
def make(lists):
    u = U.__new__(U)
    seq = iter(lists)
    last = [[]]
    def rows(settle=0.4, timeout=2.0):
        last[0] = next(seq, last[0]); return list(last[0])
    u._attachment_rows_text = rows
    return u

T = "Facesheet + receipt"
u = make([[NEW_ROW]])
check("the new file shows on a row: confirmed", u._confirm_upload(NEW, T, [], timeout=1) is True)
u = make([[OLD_ROW], [OLD_ROW, "Facesheet + receipt (name cut off)"]])
check("one more row of the type than before: confirmed", u._confirm_upload(NEW, T, [OLD_ROW], timeout=1) is True)
u = make([[OLD_ROW]] * 20)
check("return visit, upload never landed: NOT confirmed (the old row doesn't count)",
      u._confirm_upload(NEW, T, [OLD_ROW], timeout=0.5) is False)
u = make([[]])
check("new case, list shows nothing yet: undecided (the type check decides), no long wait",
      u._confirm_upload(NEW, T, [], timeout=5) is None)
u = make([[OLD_ROW], []])
check("list unreadable after the upload: undecided, not a failure",
      u._confirm_upload(NEW, T, [OLD_ROW], timeout=0.3) is None)

# the whole upload: a return visit whose upload didn't land is reported as failed
u = make([[OLD_ROW]] * 100)
u.logs = []; u.log = u.logs.append
class El:
    def click(self): pass
    def send_keys(self, v): pass
class Wait:
    def until(self, cond): return El()
u.driver = types.SimpleNamespace(execute_script=lambda *a: None)
u._type_box_shows = lambda t, timeout: True
sys.modules["uploader.attachments"].WebDriverWait = lambda *a, **k: Wait()
real_confirm = u._confirm_upload
u._confirm_upload = lambda f, t, b, timeout=8: real_confirm(f, t, b, timeout=0.3)
try:
    u.upload_single_attachment(NEW, T, Wait()); failed = False
except Exception as e:
    failed = "did not appear" in str(e)
check("return visit: an upload that didn't land fails (it is retried, not marked done)", failed)

# Reviewed: whole file name only
u = U.__new__(U)
u.logs = []; u.log = u.logs.append
clicked = []
class Btn:
    def __init__(self, row): self.row = row
    def is_displayed(self): return True
def script(js, *args):
    if "closest('tr" in js: return args[0].row
    if "triggerHandler" in js: clicked.append(args[0].row)
    return None
buttons = [Btn("scan_1.pdf Pathology"), Btn("scan_10.pdf Pathology")]
u.driver = types.SimpleNamespace(execute_script=script, find_elements=lambda by, sel: buttons)
u._scroll_specimen_lists = lambda: None
u._scroll_into_panel = lambda el: None
u._click_reviewed_for_file(r"C:\scans\scan_1.pdf", allow_last_guess=False)
check("Reviewed for scan_1 is clicked on scan_1's row, not scan_10's", clicked == ["scan_1.pdf Pathology"])
print("\nALL PASS" if ok else "\nSOME FAILED")
