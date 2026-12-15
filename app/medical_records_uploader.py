# ── Startup safety net ──────────────────────────────────────────────────────
# Started with pythonw there is no console, so an error while starting (for
# example a missing package) used to mean nothing appeared at all. This runs
# before every other import: any error that would end the program is written
# to data/logs/startup_error.txt and shown in a Windows message box.
import sys as _sys


def _report_fatal_error(exc_type, exc, tb):
    import os as _os, time as _time, traceback as _tb
    text = "".join(_tb.format_exception(exc_type, exc, tb))
    folder = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data", "logs")
    path = _os.path.join(folder, "startup_error.txt")
    try:
        _os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"{_time.strftime('%Y-%m-%d %H:%M:%S')}  Python {_sys.version.split()[0]}"
                     f"  ({_sys.executable})\n\n{text}")
    except OSError:
        path = "(could not be saved)"
    if _os.environ.get("MRU_NO_ERROR_DIALOG"):      # automated tests only
        return
    hint = ""
    if issubclass(exc_type, ImportError):
        hint = ("\n\nA Python package is missing for this Python. Run Setup\\setup.bat, "
                "or check that the shortcut points to the Python the packages were installed in.")
    message = (f"The Medical Records Uploader could not start.\n\n"
               f"{exc_type.__name__}: {exc}{hint}\n\nDetails were saved to:\n{path}")
    try:
        import ctypes as _ct
        _ct.windll.user32.MessageBoxW(0, message, "Medical Records Uploader", 0x10)
    except Exception:
        pass


_sys.excepthook = _report_fatal_error
# ────────────────────────────────────────────────────────────────────────────

import os
import sys

# The program lives in the uploader package next to this file.
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from uploader.shared import *   # noqa: F401,F403  (names the tests and replay tool use)
from uploader.reading import *  # noqa: F401,F403
from uploader.app import MedicalRecordsUploader  # noqa: F401


def main():
    root = tk.Tk()
    MedicalRecordsUploader(root)
    root.mainloop()


if __name__ == "__main__":
    main()
