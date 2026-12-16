"""The program's own copy of Poppler (it turns each PDF page into a picture for
the OCR).

Poppler is not installed: the program unpacks the newest Setup/Release-*.zip
into app/poppler/ the first time it starts, and again when a newer zip is put
in Setup/. Every page is then read with that copy, so the program never
depends on whichever Poppler happens to be on the Windows PATH."""
import os
import re
import shutil
import subprocess
import zipfile

from .shared import APP_DIR

POPPLER_DIR = os.path.join(APP_DIR, "poppler")
SETUP_DIR = os.path.join(os.path.dirname(APP_DIR), "Setup")


def _version(name):
    """(26, 9, 0) from 'poppler-26.09.0' or 'Release-26.09.0-0.zip'; None otherwise."""
    m = re.search(r"(?:poppler|Release)-(\d+)\.(\d+)\.(\d+)", name)
    return tuple(int(x) for x in m.groups()) if m else None


def _show(version):
    return "%d.%02d.%d" % version


def installed(poppler_dir=POPPLER_DIR):
    """Unpacked copies, newest first: [(version, bin folder)]."""
    found = []
    try:
        names = os.listdir(poppler_dir)
    except OSError:
        return []
    for name in names:
        ver = _version(name)
        bin_dir = os.path.join(poppler_dir, name, "Library", "bin")
        if ver and all(os.path.isfile(os.path.join(bin_dir, exe))
                       for exe in ("pdftoppm.exe", "pdfinfo.exe")):
            found.append((ver, bin_dir))
    return sorted(found, reverse=True)


def bundled(setup_dir=SETUP_DIR):
    """Poppler zips in Setup/, newest first: [(version, zip path)]."""
    try:
        names = os.listdir(setup_dir)
    except OSError:
        return []
    return sorted(((_version(n), os.path.join(setup_dir, n)) for n in names
                   if n.lower().startswith("release-") and n.lower().endswith(".zip") and _version(n)),
                  reverse=True)


def _unpack(zip_path, poppler_dir):
    """Unpack into a temporary folder, then rename it, so a half-unpacked copy
    (the program closed part-way) is never used. Returns the bin folder."""
    os.makedirs(poppler_dir, exist_ok=True)
    temp = os.path.join(poppler_dir, ".unpacking")
    shutil.rmtree(temp, ignore_errors=True)
    root = os.path.realpath(temp)
    with zipfile.ZipFile(zip_path) as z:
        for member in z.namelist():         # nothing may land outside app/poppler
            target = os.path.realpath(os.path.join(temp, member))
            if os.path.commonpath([root, target]) != root:
                raise ValueError(f"unsafe path in {os.path.basename(zip_path)}: {member}")
        z.extractall(temp)
    tops = [n for n in os.listdir(temp) if _version(n)]
    if len(tops) != 1:
        shutil.rmtree(temp, ignore_errors=True)
        raise ValueError(f"{os.path.basename(zip_path)} is not a Poppler for Windows zip")
    final = os.path.join(poppler_dir, tops[0])
    shutil.rmtree(final, ignore_errors=True)
    os.replace(os.path.join(temp, tops[0]), final)
    shutil.rmtree(temp, ignore_errors=True)
    return os.path.join(final, "Library", "bin")


def _works(bin_dir):
    """pdftoppm starts and says its version."""
    try:
        r = subprocess.run([os.path.join(bin_dir, "pdftoppm.exe"), "-v"],
                           capture_output=True, text=True, timeout=30)
        return "pdftoppm version" in (r.stderr + r.stdout)
    except (OSError, subprocess.SubprocessError):
        return False


def ensure_poppler(poppler_dir=POPPLER_DIR, setup_dir=SETUP_DIR, log=lambda msg: None):
    """The bin folder of the program's own Poppler, unpacking Setup's newest zip
    first when it is newer than the copy already unpacked. None when there is
    no copy (pages are then read with the Poppler on the PATH, if any)."""
    have = installed(poppler_dir)
    zips = bundled(setup_dir)
    if zips and (not have or zips[0][0] > have[0][0]):
        ver, zip_path = zips[0]
        log(f"Setting up Poppler {_show(ver)} from Setup (one time, a few seconds)...")
        try:
            bin_dir = _unpack(zip_path, poppler_dir)
            if _works(bin_dir):
                for _old, old_bin in have:        # the older copies are no longer used
                    shutil.rmtree(os.path.dirname(os.path.dirname(old_bin)), ignore_errors=True)
                log(f"Poppler {_show(ver)} is ready.")
                return bin_dir
            log(f"⚠ Poppler {_show(ver)} was unpacked but does not start.")
        except Exception as e:
            log(f"⚠ Could not set up Poppler {_show(ver)}: {e}")
        have = installed(poppler_dir)
    for _ver, bin_dir in have:
        if _works(bin_dir):
            return bin_dir
    on_path = shutil.which("pdftoppm")
    if on_path:
        log("⚠ The program has no Poppler of its own (Setup/Release-*.zip is missing), so it "
            f"uses the one on the PATH: {os.path.dirname(on_path)}")
    else:
        log("⚠ Poppler is missing, so scans can't be read. Put the Poppler zip "
            "(Release-*.zip) in the Setup folder and restart the program.")
    return None
