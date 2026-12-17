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
    # Started with python.exe: the error is printed. When that output goes to a pipe
    # or a file (a script, a test), a box would wait unseen for a click and leave the
    # program hanging, so none is shown. A console window (a double-clicked .py)
    # closes when the program ends, so it gets the box too.
    if _sys.stderr is not None and "pythonw" not in _os.path.basename(_sys.executable).lower():
        try:
            _sys.stderr.write(text)
            interactive = _sys.stderr.isatty()
        except Exception:
            interactive = False
        if not interactive:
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


_TITLE_START = "Medical Records Upload Automation"
_MUTEX_NAME = "Local\\MedicalRecordsUploader"


def _bring_forward_running_copy():
    """Show the window of the copy that is already open (its title starts with
    _TITLE_START; the rest shows its progress). True when one was found."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        if n and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value.startswith(_TITLE_START):
                found.append(hwnd)
                return False
        return True
    user32.EnumWindows(look, 0)
    if found:
        user32.ShowWindow(found[0], 9)            # SW_RESTORE (it may be minimized)
        user32.SetForegroundWindow(found[0])
    return bool(found)


def _already_running():
    """One copy at a time: two copies would share the upload history and settings
    (a run in the second could upload what the first just uploaded). A named
    Windows mutex is held for as long as this copy runs."""
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
        if handle and kernel32.GetLastError() == 183:        # ERROR_ALREADY_EXISTS
            return True
        sys.modules[__name__]._instance_mutex = handle       # kept until the program ends
    except Exception:
        pass                                                 # never stop the program over this
    return False


def main():
    if _already_running():
        if not _bring_forward_running_copy():
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0, "The Medical Records Uploader is already open (it may still be starting). "
                   "Use that window: two copies would share the upload history.",
                "Medical Records Uploader", 0x40)
        return
    root = tk.Tk()
    MedicalRecordsUploader(root)
    root.mainloop()


if __name__ == "__main__":
    main()
