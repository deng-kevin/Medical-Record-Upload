"""Imports, constants and the data folder, shared by every part of the program.
Each module does `from .shared import *`, so it sees the same names the
single-file program had."""
import os
import time
import re
import json
import traceback
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext, messagebox, simpledialog
import tkinter.font as tkfont
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait as _SeleniumWait


class WebDriverWait(_SeleniumWait):
    """Selenium's wait, but looking every 0.1 s instead of every 0.5 s. Each wait
    ended on average 0.25 s after SIS was already ready; a patient has about a
    dozen such waits (on the made-up SIS page: 8.7 s -> 7.2 s per patient)."""
    def __init__(self, driver, timeout, poll_frequency=0.1, ignored_exceptions=None):
        super().__init__(driver, timeout, poll_frequency=poll_frequency,
                         ignored_exceptions=ignored_exceptions)
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (TimeoutException, StaleElementReferenceException,
                                        ElementClickInterceptedException)
from selenium.webdriver.common.keys import Keys
import pytesseract
import pdf2image
import threading
import queue
import ctypes
from ctypes import wintypes
try:
    import winsound
except ImportError:          # not on Windows
    winsound = None

# Suppress the brief console flash that appears on Windows when pytesseract
# and pdf2image (poppler) spawn child processes.
if os.name == 'nt':
    _orig_popen_init = subprocess.Popen.__init__
    def _popen_no_window(self, *args, **kwargs):
        if 'creationflags' not in kwargs:
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
        _orig_popen_init(self, *args, **kwargs)
    subprocess.Popen.__init__ = _popen_no_window

# Dedicated Chrome profile that keeps the SIS login. Built from the Windows
# user folder so it works on any login without editing the script.
CHROME_PROFILE_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local"),
    "Google", "Chrome", "SeleniumProfile",
)

# Everything the program writes while it runs (logs, history, settings, OCR
# files) lives in app/data/. It all may contain patient information, so it is
# in one place to back up, wipe, or keep out of git.
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # app/
DATA_DIR = os.path.join(APP_DIR, "data")
_DATA_ITEMS = ("window_config.json", "processed_files.json", "session_data.txt",
               "ocr_debug.txt", "logs", "ocr_replay")


def _move_old_data(app_dir, data_dir):
    """One-time move of files from their old place next to the script into
    data/. Nothing is overwritten: an item already in data/ is left alone and
    the old one stays where it is. Returns notes for the log."""
    import shutil
    notes = []
    os.makedirs(data_dir, exist_ok=True)
    for name in _DATA_ITEMS:
        old, new = os.path.join(app_dir, name), os.path.join(data_dir, name)
        if not os.path.exists(old):
            continue
        if os.path.exists(new):
            if os.path.isdir(old) and os.path.isdir(new):
                for child in os.listdir(old):
                    src, dst = os.path.join(old, child), os.path.join(new, child)
                    if not os.path.exists(dst):
                        shutil.move(src, dst)
                try:
                    os.rmdir(old)
                except OSError:
                    notes.append(f"Note: some files in {name} were left in place (already in data).")
            else:
                notes.append(f"Note: {name} is in both app and app/data; using the one in data.")
            continue
        try:
            shutil.move(old, new)
            notes.append(f"Moved {name} into the data folder.")
        except OSError as e:
            notes.append(f"Note: could not move {name} into the data folder ({e}).")
    return notes


__all__ = ['APP_DIR', 'By', 'CHROME_PROFILE_DIR', 'DATA_DIR', 'EC', 'ElementClickInterceptedException', 'Keys', 'StaleElementReferenceException', 'TimeoutException', 'WebDriverWait', '_DATA_ITEMS', '_move_old_data', 'ctypes', 'filedialog', 'json', 'messagebox', 'os', 'pdf2image', 'pytesseract', 'queue', 're', 'scrolledtext', 'error_detail', 'short_error', 'short_trace', 'simpledialog', 'subprocess', 'threading', 'time', 'tk', 'tkfont', 'traceback', 'ttk', 'webdriver', 'winsound', 'wintypes']


def short_error(e):
    """An error's message without Selenium's native backtrace and 'Session info'
    lines (25+ lines of '(No symbol)' that say nothing): its first real line."""
    text = str(e).strip()
    for cut in ("\n  (Session info", "\nStacktrace:", "(Session info"):
        text = text.split(cut)[0]
    text = text.strip().splitlines()[0] if text.strip() else type(e).__name__
    return text[:300]


def error_detail(e, timeout_text="SIS didn't answer in time"):
    """short_error without Selenium's "Message:" prefix. A wait that ran out with
    no message ("Message: None") reads `timeout_text`."""
    text = re.sub(r"^(Message:\s*)+", "", short_error(e)).strip()
    if text in ("", "None", "TimeoutException"):
        return timeout_text if "Timeout" in type(e).__name__ else type(e).__name__
    return text


def short_trace():
    """Where the error being handled happened, in this program's own files only,
    then the error's first line: a few lines instead of the full traceback."""
    import sys as _sys
    etype, e, tb = _sys.exc_info()
    if tb is None:
        return ""
    lines = [f"{os.path.basename(f.filename)}:{f.lineno} in {f.name}: {(f.line or '').strip()[:90]}"
             for f in traceback.extract_tb(tb) if "uploader" in f.filename.replace("\\", "/")]
    return "\n      ".join(lines[-4:] + [f"{etype.__name__}: {short_error(e)}"])
