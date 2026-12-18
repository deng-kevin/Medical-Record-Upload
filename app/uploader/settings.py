"""Upload history (processed_files.json) and remembered settings (window size, options)."""
from .shared import *  # noqa: F401,F403  (imports and constants, as in the single file)
from .reading import *  # noqa: F401,F403  (the OCR text readers)


class SettingsMixin:

    # ------------------------------------------------------------------ #
    #  Processed-files history                                            #
    # ------------------------------------------------------------------ #

    def _load_processed_files(self):
        """Load the set of already-processed full file paths from disk.

        A missing file is a normal first run. A file that exists but cannot be
        read is NOT treated as empty silently: it is copied aside for recovery
        and self._processed_load_error is set so the user is warned at startup."""
        self._processed_entries = []
        self._processed_load_error = None
        if not os.path.exists(self._processed_path):
            return set()
        try:
            with open(self._processed_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if not isinstance(data, list):
                raise ValueError("expected a list of entries")
        except Exception as e:
            backup = self._processed_path + time.strftime(".unreadable-%Y%m%d_%H%M%S")
            try:
                import shutil
                shutil.copy2(self._processed_path, backup)
                where = f"A copy of the unreadable file was saved as:\n{backup}"
            except Exception:
                where = "The unreadable file could not be copied."
            self._processed_load_error = (
                f"The processed-files history could not be read ({e}).\n\n"
                f"Files uploaded in earlier runs will NOT be skipped, so processing the "
                f"same folder again would upload them a second time.\n\n{where}"
            )
            return set()
        # Support both old entries (filename only) and new entries (filepath)
        self._processed_entries = [e for e in data if isinstance(e, dict)]
        paths = set()
        for entry in self._processed_entries:
            if "filepath" in entry:
                paths.add(entry["filepath"])
            elif "filename" in entry:
                paths.add(entry["filename"])
        return paths

    def _write_processed_atomic(self):
        """Write the history to a temp file, then swap it in. A crash or power
        loss mid-write leaves the previous complete file in place."""
        tmp = self._processed_path + ".tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(self._processed_entries, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self._processed_path)

    def _mark_processed(self, filepath):
        """Record a full file path as successfully processed and persist to disk."""
        self._processed_files.add(filepath)
        existing = {e.get("filepath", e.get("filename", "")) for e in self._processed_entries}
        if filepath in existing:
            return
        self._processed_entries.append({
            "filepath":  filepath,
            "filename":  os.path.basename(filepath),
            "timestamp": time.strftime('%Y-%m-%d %H:%M:%S'),
            "mode":      self.mode.get()
        })
        try:
            self._write_processed_atomic()
            if self.__dict__.pop("_history_save_failed", False):
                self.log("The upload history is saved again (it has every upload of this session).")
        except Exception as e:
            self.log(f"⚠ Could not save processed-files history: {e}")
            if not self.__dict__.get("_history_save_failed"):
                self._history_save_failed = True     # one box per problem, not one per patient
                self._ui(messagebox.showwarning, "Upload history not saved",
                         f"The list of uploaded files could not be saved:\n{e}\n\n"
                         "Uploads go on, and this session remembers them. It is saved again "
                         "at the next upload once the problem is gone (for example, a full "
                         "disk). Until then, a new session would not know about them.")

    def clear_processed_history(self):
        """Forget the processed-files history (the Clear History button). The file is
        kept aside as processed_files.json.cleared-<date>, so a mistaken clear can be
        undone by renaming it back; the 3 newest such copies are kept. Returns the
        copy's path ("" when there was no file), or None when it could not be cleared."""
        kept = ""
        if os.path.exists(self._processed_path):
            kept = self._processed_path + time.strftime(".cleared-%Y%m%d_%H%M%S")
            try:
                os.replace(self._processed_path, kept)
            except Exception as e:
                saved = self._processed_entries
                try:                              # renaming failed: empty it instead
                    self._processed_entries = []
                    self._write_processed_atomic()
                    kept = ""
                except Exception:
                    # Not cleared: the history in memory stays whole, so the next
                    # upload doesn't save a history of one file over the real one.
                    self._processed_entries = saved
                    self.log(f"⚠ Could not clear the history: {e}")
                    return None
            folder = os.path.dirname(self._processed_path)
            base = os.path.basename(self._processed_path) + ".cleared-"
            old = sorted(f for f in os.listdir(folder) if f.startswith(base))
            for f in old[:-3]:
                try:
                    os.remove(os.path.join(folder, f))
                except OSError:
                    pass
        self._processed_files = set()
        self._processed_entries = []
        self.log("Processed files history cleared — all files will be re-processed."
                 + (f" (A copy was kept: {os.path.basename(kept)})" if kept else ""))
        try:
            forgot = self._forget_check_results()
            if forgot:
                self.log(f"What earlier Check Files found ({forgot} scan(s): MRNs, typed answers, "
                         "SIS checks) was forgotten too — the next Check Files reads every scan again.")
        except Exception:
            pass
        return kept

    def _load_settings(self):
        """Read window_config.json (window size + remembered options)."""
        try:
            with open(self._config_path, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            return cfg if isinstance(cfg, dict) else {}
        except Exception:
            return {}

    @staticmethod
    def _on_a_screen(x, y, w):
        """True when the window's title bar at (x, y) is on a connected monitor.
        A position saved on a monitor that is now unplugged opens off-screen."""
        try:
            class POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
            monitor_from_point = ctypes.windll.user32.MonitorFromPoint
            monitor_from_point.restype = ctypes.c_void_p
            return bool(monitor_from_point(POINT(x + min(w, 300) // 2, y + 15), 0))  # 0: none if off-screen
        except Exception:
            return True

    @classmethod
    def _checked_geometry(cls, saved, default="950x750"):
        """The saved 'WxH+X+Y', made safe: at least 600x450, and without the
        position when that is off every monitor (Windows then places it)."""
        m = re.fullmatch(r"(\d+)x(\d+)(?:([+-]-?\d+)([+-]-?\d+))?", str(saved or ""))
        if not m:
            return default
        w, h = max(600, int(m.group(1))), max(450, int(m.group(2)))
        if m.group(3) is None:
            return f"{w}x{h}"
        x, y = int(m.group(3).replace("+-", "-").lstrip("+")), int(m.group(4).replace("+-", "-").lstrip("+"))
        if not cls._on_a_screen(x, y, w):
            return f"{w}x{h}"
        return f"{w}x{h}+{x}+{y}".replace("+-", "-")

    def _restore_window_geometry(self):
        """Apply saved window size/position (kept on a connected monitor), and
        maximize it again if it was maximized."""
        default = "950x750"
        try:
            self.root.geometry(self._checked_geometry(self._settings.get("geometry"), default))
        except Exception:
            self.root.geometry(default)
        if self._settings.get("maximized"):
            try:
                self.root.state("zoomed")
            except Exception:
                pass

    def _pdfs_in(self, folder):
        try:
            return sorted(f for f in os.listdir(folder) if f.lower().endswith(".pdf"))
        except OSError:
            return []

    def _folder_done(self, folder):
        """Every patient (Records: every facesheet) in the folder is uploaded."""
        pdfs = self._pdfs_in(folder)
        keys = pdfs[::3] if self.mode.get() == "Records" else pdfs
        done = getattr(self, "_processed_files", None) or set()
        return bool(keys) and all(os.path.join(folder, f) in done for f in keys)

    @staticmethod
    def _name_pattern(folder):
        """A folder name with its digits blanked: 'Scan 0501' and 'Scan 0502' match,
        'Scan PATH' or 'Certificates' don't."""
        return re.sub(r"\d+", "#", os.path.basename(os.path.normpath(folder or "")).lower())

    def _pick_start_folder(self, saved, avoid=()):
        """The folder to open at startup, and why when it isn't the last one.
        Each day's scans arrive as a new folder beside the last one. When the
        last folder is all uploaded (or gone), the newest folder beside it that
        still has scans not uploaded is opened instead: only a folder named like
        it (the same name but for its digits), and never one in `avoid` (the other
        mode's folder)."""
        saved = saved or ""
        avoid = {os.path.normcase(os.path.normpath(a)) for a in avoid if a}
        pattern = self._name_pattern(saved)
        here = os.path.isdir(saved)
        if here and not self._folder_done(saved):
            return saved, ""
        parent = os.path.dirname(saved)
        if not saved or not os.path.isdir(parent):
            return (saved if here else ""), ""
        newest = lambda d: max((os.path.getmtime(os.path.join(d, f)) for f in self._pdfs_in(d)), default=0)
        after = newest(saved) if here else 0
        options = []
        for name in os.listdir(parent):
            d = os.path.join(parent, name)
            if (d == saved or self._name_pattern(d) != pattern
                    or os.path.normcase(os.path.normpath(d)) in avoid
                    or not os.path.isdir(d) or not self._pdfs_in(d) or self._folder_done(d)):
                continue
            when = newest(d)
            if when > after:
                options.append((when, d))
        if not options:
            return (saved if here else ""), ""
        pick = max(options)[1]
        last = os.path.basename(saved)
        why = (f"The last folder ({last}) is all uploaded, so the newest folder beside it with scans "
               f"not uploaded yet was opened: {os.path.basename(pick)}" if here else
               f"The last folder ({last}) is no longer there, so the newest folder beside it was "
               f"opened: {os.path.basename(pick)}")
        return pick, why

    # ------------------------------------------------------------------ #
    #  Each mode keeps its own folder (Records scans and Pathology reports  #
    #  usually live in different folders)                                   #
    # ------------------------------------------------------------------ #
    def _mode_folders(self):
        """{"Records": folder, "Pathology": folder}: the folder each mode's last
        Check Files used. Before there was one per mode, the single saved folder
        counts for the mode saved with it."""
        s = self.__dict__.get("_settings") or {}
        m = s.get("mode_folders")
        m = dict(m) if isinstance(m, dict) else {}
        if not m and s.get("batch_folder") and s.get("mode") in ("Records", "Pathology"):
            m[s["mode"]] = s["batch_folder"]
        return {k: v for k, v in m.items() if k in ("Records", "Pathology") and isinstance(v, str) and v}

    def _other_mode_folder(self):
        mode = self.mode.get() if "mode" in self.__dict__ else "Records"
        return self._mode_folders().get("Pathology" if mode == "Records" else "Records", "")

    def _remember_mode_folder(self, mode, folder):
        """Check Files ran on `folder` in `mode`: it is that mode's folder now. A
        folder picked with Browse stays put on mode switches only until then."""
        self._browsed = False
        settings = self.__dict__.get("_settings")
        if not folder or mode not in ("Records", "Pathology") or not isinstance(settings, dict):
            return
        try:   # a convenience: it must never stop Check Files
            m = self._mode_folders()
            if m.get(mode) == folder:
                return
            m[mode] = folder
            settings["mode_folders"] = m
            self._ui(self._save_settings)
        except Exception:
            pass

    def _folder_for_mode(self):
        """Main thread, the mode was just changed: open that mode's own folder,
        unless a folder was picked with Browse and not used yet (your pick stays),
        or something is running. Returns the folder opened, or None."""
        if (self.__dict__.get("_restoring_settings") or self.__dict__.get("_browsed")
                or self.__dict__.get("_run_active") or self.__dict__.get("_checking")
                or self.__dict__.get("processing")):
            return None
        mode = self.mode.get()
        target = self._mode_folders().get(mode)
        if not target:
            return None
        pick, why = self._pick_start_folder(target, avoid=[self._other_mode_folder()])
        if not pick or not os.path.isdir(pick) or pick == self.batch_folder:
            return None
        self.log(f"{mode} folder opened: {pick}")
        if why:
            self.log(why)
        self._select_batch_folder(pick)
        self._save_settings()
        return pick

    def _sibling_names(self, folder):
        try:
            parent = os.path.dirname(folder)
            return {n for n in os.listdir(parent) if os.path.isdir(os.path.join(parent, n))}
        except OSError:
            return set()

    def _switch_to_new_folder(self):
        """Main thread, when nothing runs: the open folder is all uploaded (or gone)
        and a NEW folder of scans has appeared beside it since it was chosen (the
        next day's scans, with the program left open): open that one, as at
        startup. A folder that was already there (one you browsed back to on
        purpose) never takes over. Returns the folder opened, or None."""
        folder = self.batch_folder
        if (not folder or self.__dict__.get("_run_active") or self.__dict__.get("_checking")
                or self.__dict__.get("processing")):
            return None
        try:
            if self.root.grab_current() is not None:      # a question box is open
                return None
        except Exception:
            pass
        pick, why = self._pick_start_folder(folder, avoid=[self._other_mode_folder()])
        seen = self.__dict__.get("_siblings_seen")
        if not pick or pick == folder or seen is None or os.path.basename(pick) in seen:
            return None
        self.log("")
        self.log("New scans: " + why.replace("was opened", "is opened now"))
        self._select_batch_folder(pick)
        self._save_settings()
        return pick

    def _folder_signature(self, folder):
        """The scans in the folder: (name, size) of every PDF. None when unreadable."""
        try:
            return tuple(sorted((f, os.path.getsize(os.path.join(folder, f)))
                                for f in os.listdir(folder) if f.lower().endswith(".pdf")))
        except OSError:
            return None

    def _notice_folder_changes(self):
        """Main thread, when nothing runs: scans added to (or still being written
        into) the open folder since it was read. The file count is updated and the
        new scans are read in the background; after Check Files, the log says the
        new ones were not checked (the run reads them as it goes)."""
        folder = self.batch_folder
        if (not folder or self.__dict__.get("_run_active") or self.__dict__.get("_checking")
                or self.__dict__.get("processing")):
            return False
        sig = self._folder_signature(folder)
        if sig is None:
            return False      # can't be read right now (a network drive): keep the last list
        before = self.__dict__.get("_folder_sig")
        self._folder_sig = sig
        if before is None or sig == before:
            return False
        added = len({n for n, _ in sig} - {n for n, _ in before})
        self._update_files_label()
        self._schedule_preread()
        # The log says it once per Check Files; after that only the status beside
        # Check Files keeps count, so scanning a stack doesn't add a line per scan.
        # Before Check Files nothing is logged: the file count above shows it.
        if self.check_files_complete:
            # Everything added since Check Files, not only since the last minute.
            checked = self.__dict__.get("_names_at_check")
            since = (len({n for n, _ in sig} - checked) if checked is not None else added)
            mode = self.mode.get() if "mode" in self.__dict__ else "Records"
            if since and mode == "Records":
                who = (f", {since // 3} patient(s)" if since % 3 == 0 else
                       f" — not a multiple of 3 yet, so a patient may still be scanning")
            elif since:
                who = f", {since} report(s)"
            if not self.__dict__.get("_new_since_logged"):
                self._new_since_logged = True
                if since:
                    self.log(f"New scans since Check Files: {since} file(s){who}. Click Check Files "
                             "again to check them before the run; otherwise the run reads them as "
                             "it goes. (More scans are counted beside Check Files, not here.)")
                else:
                    self.log("Scans in the folder changed since Check Files (files still being "
                             "written?). Click Check Files again to check them before the run; "
                             "otherwise the run reads them as it goes.")
            self._show_new_since(since)
        return True

    def _show_new_since(self, since):
        """The status beside Check Files, plus a live count of scans added since it."""
        label = self.__dict__.get("check_status_label")
        if label is None:
            return
        try:
            base = self.__dict__.get("_status_base")
            if base is None:
                base = self._status_base = str(label.cget("text"))
            extra = f"  ·  {since} new since" if since else "  ·  folder changed"
            label.config(text=base + extra, foreground="orange")
        except Exception:
            pass

    def _new_folder_tick(self):
        """Every minute: a new day's folder, or new scans in this one (never raises)."""
        for step in (self._switch_to_new_folder, self._notice_folder_changes):
            try:
                step()
            except Exception:
                pass
        try:
            self.root.after(60000, self._new_folder_tick)
        except Exception:
            pass

    def _apply_look(self):
        """The Windows 11 look (the Sun Valley theme, package sv-ttk), unless it
        is switched off in Settings. Returns a note for the log, or "".

        Called before the window is built: the theme recolours classic Tk
        widgets that are still on their default colours, so the program's own
        colours (Start/Stop, the log's run banners) set afterwards stay as they are."""
        self.win11_look = tk.BooleanVar(value=self._settings.get("win11_look", True) is not False)
        if not self.win11_look.get():
            return ""
        try:
            import sv_ttk
            sv_ttk.set_theme("light", self.root)
            # The theme sets its colours when its "theme changed" event is handled,
            # which is after the window is built, and that would undo colours the
            # window sets itself (the white log). Set them now instead, while there
            # is nothing to recolour. (configure_colors is the theme's own step.)
            try:
                self.root.tk.call("configure_colors")
            except tk.TclError:
                pass
            self._compact_look()
            return ""
        except ImportError:
            return ("Note: the Windows 11 look needs the sv-ttk package (run Setup\\setup.bat). "
                    "Using the plain look.")
        except Exception as e:
            return f"Note: the Windows 11 look could not be loaded ({e}). Using the plain look."

    def _compact_look(self):
        """The theme's text is 14 px and its checkboxes have wide padding, so the
        same window held less. Use Windows' usual 9 pt text (12 px, as in the
        plain look) and closer checkboxes and radio buttons."""
        try:
            for name in ("SunValleyBodyFont", "SunValleyBodyStrongFont", "SunValleyCaptionFont"):
                tkfont.nametofont(name, root=self.root).configure(size=-12)
            style = ttk.Style(self.root)
            style.configure("TCheckbutton", padding=2)
            style.configure("TRadiobutton", padding=2)
            line = tkfont.nametofont("SunValleyBodyFont", root=self.root).metrics("linespace")
            style.configure("Treeview", rowheight=line + 5)
        except Exception:
            pass   # the theme's own sizes: bigger, but everything still works

    def _apply_saved_settings(self):
        """Restore the options used last time. Test Mode is deliberately not
        remembered: it should be switched on on purpose each time."""
        s = self._settings
        try:
            if s.get("url"):
                self.url_entry.delete(0, tk.END)
                self.url_entry.insert(0, s["url"])
            if s.get("tesseract_path"):
                self.tesseract_entry.delete(0, tk.END)
                self.tesseract_entry.insert(0, s["tesseract_path"])
            if s.get("mode") in ("Records", "Pathology"):
                self._restoring_settings = True       # not a mode switch: no folder change
                try:
                    self.mode.set(s["mode"])
                finally:
                    self._restoring_settings = False
            if self.mode.get() == "Records" and "auto_close_case" in s:
                self.auto_close_case.set(bool(s["auto_close_case"]))
            if isinstance(s.get("sis_check"), bool):
                self.sis_check.set(s["sis_check"])
            if isinstance(s.get("pause_between"), int):
                pause = s["pause_between"]
                # The old default was 1 s; the script now waits for SIS itself.
                # Move the untouched old default to 0 once; any other value is kept.
                if pause == 1 and not s.get("pause_default_v2"):
                    pause = 0
                self.pause_between.set(max(0, min(30, pause)))
            start = self._mode_folders().get(self.mode.get()) or s.get("batch_folder")
            folder, why = self._pick_start_folder(start, avoid=[self._other_mode_folder()])
            if folder:
                self._select_batch_folder(folder, announce=False)
                if why:
                    self.log(why)
        except Exception as e:
            self.log(f"Note: could not restore saved settings: {e}")
        # Show the Settings section if the user had it open, or if Tesseract
        # can't be found (so the wrong path is visible right away).
        if s.get("show_settings") or not os.path.isfile(self.tesseract_entry.get()):
            self._toggle_settings(show=True)

    def _sis_check_enabled(self):
        """The Settings box 'SIS check' (on when there is no box, as before it existed)."""
        var = self.__dict__.get("sis_check")
        try:
            return True if var is None else bool(var.get())
        except Exception:
            return True

    # ── Cases a run couldn't close ─────────────────────────────────────
    def _unclosed_path(self):
        return os.path.join(self._data_dir, "unclosed_cases.json")

    def _load_unclosed(self, for_change=False):
        """[{mrn, date, file, reason, when}] — [] when there is none or it can't be read.
        A file that isn't a list of cases is copied aside first (…json.unreadable-<date>),
        so the next save doesn't wipe out the cases it listed without a trace. A file
        that can't be opened for a moment (Windows: being replaced, or an antivirus
        scan) is tried again; if it still can't, for_change=True raises OSError so the
        change is skipped instead of saving a list without the cases on file."""
        path = self._unclosed_path()
        for attempt in range(5):
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
                break
            except FileNotFoundError:
                return []
            except OSError:
                if attempt == 4:
                    if for_change:
                        raise
                    return []
                time.sleep(0.1)
        try:
            data = json.loads(text)
            if not isinstance(data, list):
                raise ValueError("expected a list")
            return [e for e in data if isinstance(e, dict) and e.get("mrn") and e.get("date")]
        except Exception as e:
            try:
                import shutil
                kept = path + time.strftime(".unreadable-%Y%m%d_%H%M%S")
                shutil.copy2(path, kept)
                os.remove(path)
                self.log(f"⚠ The list of unclosed cases could not be read ({e}). It was kept as "
                         f"{os.path.basename(kept)} in app/data and a new list was started.")
            except Exception:
                pass
            return []

    def _save_unclosed(self, items):
        try:
            tmp = self._unclosed_path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(items, f, indent=1)
            for attempt in range(5):      # the list may be open for a moment (Windows)
                try:
                    os.replace(tmp, self._unclosed_path())
                    break
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.1)
        except Exception as e:
            self.log(f"⚠ Could not save the list of unclosed cases: {e}")
        self._ui(self._refresh_close_cases_btn)

    def _note_unclosed(self, mrn, date, file_path, reason):
        """A run left this case open: keep it for Close Unclosed Cases (one entry per
        MRN + case date; a newer reason replaces the old one)."""
        with self.__dict__.setdefault("_unclosed_lock", threading.Lock()):
            try:
                items = [e for e in self._load_unclosed(for_change=True)
                         if (e["mrn"], e["date"]) != (mrn, date)]
            except OSError as e:
                self.log(f"⚠ The list of unclosed cases couldn't be opened ({e}); "
                         f"MRN {mrn}, case {date} was not added to it")
                return
            items.append({"mrn": mrn, "date": date, "file": os.path.basename(file_path or ""),
                          "reason": reason, "when": time.strftime("%Y-%m-%d %H:%M")})
            self._save_unclosed(items)

    def _set_unclosed_reason(self, mrn, date, reason):
        """Update why a listed case is still open (its place in the list stays)."""
        with self.__dict__.setdefault("_unclosed_lock", threading.Lock()):
            try:
                items = self._load_unclosed(for_change=True)
            except OSError:
                return                    # left as it is: never saved without the others
            for e in items:
                if (e["mrn"], e["date"]) == (mrn, date):
                    e["reason"] = reason
            self._save_unclosed(items)

    def _forget_unclosed(self, mrn, date):
        """The case is closed now (by a run or by Close Unclosed Cases)."""
        with self.__dict__.setdefault("_unclosed_lock", threading.Lock()):
            try:
                items = self._load_unclosed(for_change=True)
            except OSError:
                return                    # left as it is: never saved without the others
            keep = [e for e in items if (e["mrn"], e["date"]) != (mrn, date)]
            if len(keep) != len(items):
                self._save_unclosed(keep)

    def _delete_unclosed(self, entry):
        """Take a case off the list without closing it (the user's Delete button). True
        once it is really off the file; False when the list couldn't be changed."""
        key = (entry["mrn"], entry["date"])
        self._forget_unclosed(*key)
        try:
            gone = all((e["mrn"], e["date"]) != key for e in self._load_unclosed(for_change=True))
        except OSError:
            gone = False
        self.log(f"Close Unclosed Cases: MRN {key[0]}, case {key[1]} "
                 + ("deleted from the list (not closed in SIS)" if gone else "could not be deleted from the list"))
        return gone

    def _restore_unclosed(self, entry):
        """Undo a Delete: the case is back on the list as it was. True when it is."""
        key = (entry["mrn"], entry["date"])
        with self.__dict__.setdefault("_unclosed_lock", threading.Lock()):
            try:
                items = self._load_unclosed(for_change=True)
                if all((e["mrn"], e["date"]) != key for e in items):
                    self._save_unclosed(items + [entry])
                back = any((e["mrn"], e["date"]) == key for e in self._load_unclosed(for_change=True))
            except OSError:
                back = False
        self.log(f"Close Unclosed Cases: MRN {key[0]}, case {key[1]} "
                 + ("put back on the list" if back else "could not be put back on the list"))
        return back

    def _refresh_close_cases_btn(self):
        """Main thread: 'Close Unclosed Cases (N)', usable when N > 0 and nothing runs."""
        btn = self.__dict__.get("close_cases_btn")
        if btn is None:
            return
        items = self._load_unclosed()
        n = len(items)
        self._close_cases_tip = self._unclosed_summary(items)
        busy = bool(self.__dict__.get("_run_active") or self.__dict__.get("_checking"))
        try:
            btn.config(text=f"Close Unclosed Cases ({n})" if n else "Close Unclosed Cases")
            btn.state(["disabled"] if busy or not n else ["!disabled"])
        except Exception:
            pass

    def _pause_secs(self):
        """Pause between patients, in seconds (0 to 30). The box takes typed text:
        when it is empty or not a number, the last saved value is used, so the
        run never stops over it."""
        try:
            pause = int(self.pause_between.get())
        except Exception:
            pause = self.__dict__.get("_settings", {}).get("pause_between", 0)
            pause = pause if isinstance(pause, int) else 0
        return max(0, min(30, pause))

    def _learned_secs(self, mode):
        """Seconds per patient (Records) or per report (Pathology), learned from
        recent runs on this computer. None before the first run of that mode."""
        try:
            v = (self._settings.get("secs_per_item") or {}).get(mode)
            return float(v) if v and 1 <= float(v) <= 3600 else None
        except (AttributeError, TypeError, ValueError):
            return None

    def _learn_secs(self, mode, run_avg, count):
        """After a run: blend its time per patient/report into the remembered one
        (the newest run counts most, so a slower or faster SIS shows up soon)."""
        if count < 2 or not (1 <= run_avg <= 3600):
            return      # too few to say, or a clock jump
        old = self._learned_secs(mode)
        new = run_avg if old is None else 0.6 * run_avg + 0.4 * old
        d = self._settings.get("secs_per_item")
        d = dict(d) if isinstance(d, dict) else {}
        d[mode] = round(new, 1)
        self._settings["secs_per_item"] = d
        self._ui(self._save_settings)

    @staticmethod
    def _duration_words(secs):
        """'under a minute', '12 min', '1 h 5 min'."""
        mins = int(round(secs / 60))
        if mins < 1:
            return "under a minute"
        h, m = divmod(mins, 60)
        return f"{h} h {m} min" if h else f"{m} min"

    def _save_settings(self):
        """Persist window size/position and the current options."""
        pause = self._pause_secs()
        try:
            state = self.root.state()
            # Maximized or minimized: keep the last normal size and position,
            # and remember "maximized" (Tk reports the full screen at -8,-8).
            geometry = (self.root.winfo_geometry() if state == "normal"
                        else self._settings.get("geometry", "950x750"))
            if state != "iconic":
                self._settings["maximized"] = state == "zoomed"
            self._settings.update({
                "geometry":        geometry,
                "mode":            self.mode.get(),
                "auto_close_case": bool(self.auto_close_case.get()),
                "pause_between":   pause,
                "sis_check":       self._sis_check_enabled(),
                "win11_look":      bool(self.win11_look.get()) if "win11_look" in self.__dict__
                                   else self._settings.get("win11_look", True),
                "batch_folder":    self.batch_folder or self._settings.get("batch_folder", ""),
                "url":             self.url_entry.get().strip(),
                "tesseract_path":  self.tesseract_entry.get().strip(),
                "show_settings":   bool(self._settings_visible),
                "pause_default_v2": True,
            })
            tmp = self._config_path + ".tmp"
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self._settings, f, indent=2)
            os.replace(tmp, self._config_path)
            self._settings_save_warned = False
        except Exception as e:
            # Said once (it is called often), so lost settings are never a mystery.
            if not self.__dict__.get("_settings_save_warned"):
                self._settings_save_warned = True
                try:
                    self.log(f"⚠ Settings could not be saved ({short_error(e)}); they will be "
                             f"lost when the program closes.")
                except Exception:
                    pass
