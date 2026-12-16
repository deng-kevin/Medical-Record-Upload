"""Opening Chrome: a Chrome already on the profile is waited for (then opened
automatically), a lockfile left by a crash doesn't block, Chrome starts in the
background, and Open Browser never starts a second Chrome."""
import os, sys, time, types, ctypes, tempfile, threading, importlib.util
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app", "medical_records_uploader.py")
sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location("u", SCRIPT)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
sys.excepthook = sys.__excepthook__
threading.excepthook = threading.__excepthook__
B = sys.modules["uploader.browser"]
U = m.MedicalRecordsUploader

ok = True
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

# ── the profile lock, as a running Chrome holds it ──
profile = tempfile.mkdtemp(prefix="profile_")
B.CHROME_PROFILE_DIR = profile
lock = os.path.join(profile, "lockfile")
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.restype = ctypes.c_void_p
def hold():
    """Open the lockfile with no sharing, like Chrome does."""
    h = k32.CreateFileW(lock, 0x40000000, 0, None, 4, 0x80, None)   # GENERIC_WRITE, no share, OPEN_ALWAYS
    assert h not in (None, ctypes.c_void_p(-1).value), ctypes.get_last_error()
    return h
check("no lockfile: not in use", not U._profile_in_use())
open(lock, "w").close()
check("lockfile left by a crash: not in use", not U._profile_in_use())
h = hold()
check("lockfile held by a running Chrome: in use", U._profile_in_use())
k32.CloseHandle(ctypes.c_void_p(h))

# ── a fake program ──
later = []
def make():
    u = U.__new__(U)
    u.logs = []; u.log = u.logs.append
    u.driver = None
    u.url_entry = types.SimpleNamespace(get=lambda: "https://example.test/")
    u.root = types.SimpleNamespace(after=lambda ms, fn: later.append((ms, fn)))
    u._ui = lambda f, *a, **k: f(*a, **k)
    return u
started = []
gate = threading.Event()
class FakeChrome:
    def __init__(self, options=None):
        started.append(self); gate.wait(5)
        self.window_handles = ["main"]
    def get(self, url): self.url = url
    def quit(self): self.quit_called = True
m.webdriver.Chrome = B.webdriver.Chrome = FakeChrome

u = make()
t0 = time.time(); u.open_browser(); returned = time.time() - t0
check("Open Browser returns at once while Chrome starts", returned < 0.5 and u.driver is None)
u.open_browser()
check("a second click while Chrome starts doesn't start another", any("already starting" in l for l in u.logs))
gate.set(); u._browser_thread.join(5)
check("Chrome started once, on the SIS address", len(started) == 1 and u.driver.url == "https://example.test/")
check("sign-in message logged", "Please log in to SIS Complete, Switch to Nursing Mode" in u.logs)
u.open_browser()
check("Open Browser with Chrome open: no second Chrome", len(started) == 1 and "Chrome is already open." in u.logs)

class Closed:
    quit_called = False
    @property
    def window_handles(self): raise RuntimeError("no such window")
    def quit(self): Closed.quit_called = True
u.driver = Closed()
u.open_browser(); u._browser_thread.join(5)
check("Chrome window closed by hand: Open Browser starts a new one",
      len(started) == 2 and Closed.quit_called and isinstance(u.driver, FakeChrome))

# ── another Chrome has the profile: wait for it, then open ──
u = make(); later.clear(); started.clear()
h = hold()
u.open_browser()
check("profile in use: Chrome not started, user told", not started and any("already open" in l for l in u.logs))
check("…and it is looked at again in 2 s", later and later[-1][0] == 2000)
ms, fn = later.pop(); fn()
check("still open: looked at again", not started and later and later[-1][0] == 2000)
k32.CloseHandle(ctypes.c_void_p(h))
ms, fn = later.pop(); fn()
u._browser_thread.join(5)
check("closed: the browser opens by itself", len(started) == 1 and any("opening the browser now" in l for l in u.logs))

# ── startup ──
calls = []
u = make(); later.clear()
u._profile_in_use = lambda: True
B.messagebox.showwarning = lambda *a, **k: calls.append(a)
check("startup with the profile in use: warns and reports it", u.close_existing_chrome() is True and calls)
u._profile_in_use = lambda: False
check("startup with the profile free: no warning", u.close_existing_chrome() is False and len(calls) == 1)

# ── signed out of SIS mid-run: wait for sign in, then go on ──
class Pw:
    def __init__(self, shown=True): self.shown = shown
    def is_displayed(self): return self.shown
class SisPage:
    window_handles = ["main"]
    def __init__(self): self.signed_out = True
    def find_elements(self, by, sel):
        return [Pw()] if self.signed_out and "password" in sel else []
def run_like(answers, sign_in_after=1):
    u = make(); u.processing = True
    u.driver = SisPage()
    u._set_title_progress = lambda t: None
    asked = []
    def box(*a, **k):
        asked.append(a)
        if len(asked) >= sign_in_after: u.driver.signed_out = False
        return answers[len(asked) - 1]
    u._ui_wait = lambda f, *a, **k: box(*a, **k)
    return u, asked, u._stop_if_browser_gone()
u, asked, stopped = run_like([True])
check("signed out: the run waits, the user signs in and clicks OK, the run goes on",
      not stopped and u.processing and len(asked) == 1 and "Signed in again: the run goes on." in u.logs)
u, asked, stopped = run_like([True, True], sign_in_after=2)
check("OK while still on the sign-in page: asked again", not stopped and len(asked) == 2
      and "Still on the sign-in page." in u.logs)
u, asked, stopped = run_like([False])
check("Cancel: the run stops with the reason", stopped and not u.processing
      and u._stop_reason == "Run stopped: signed out of SIS.")
u = make(); u.processing = True; u.driver = SisPage(); u.driver.signed_out = False
u._ui_wait = lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked"))
check("signed in (an ordinary failure): nothing asked, the run goes on",
      u._stop_if_browser_gone() is False and u.processing)
u = make(); u.processing = True; u.driver = SisPage()
u.driver.find_elements = lambda by, sel: [Pw(shown=False)]
u._ui_wait = lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked"))
check("a hidden password box doesn't count as signed out", u._stop_if_browser_gone() is False)
u = make(); u.processing = True; u.driver = SisPage()
u.driver.find_elements = lambda by, sel: [Pw()]      # a password box AND the SIS search box
u._ui_wait = lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked"))
check("a password box inside SIS (search box showing) doesn't count as signed out",
      u._stop_if_browser_gone() is False)
print("\nALL PASS" if ok else "\nSOME FAILED")
