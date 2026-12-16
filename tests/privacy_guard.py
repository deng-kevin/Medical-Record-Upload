"""Privacy guard: stop this center's details from entering git.

Reads app/data/site.json (kept out of git) and looks for its values in files:
  - the SIS web address and its account name,
  - every ordering physician's name, in any order ("Last, First", "First Last",
    ("last", "first")),
  - "private_words": any extra words to keep out (street, city, initials, ...).
A match prints the file, line and KIND of value, never the value itself.

  python tests/privacy_guard.py              every tracked file (and its working copy)
  python tests/privacy_guard.py --staged     what is staged for the next commit (pre-commit hook)
  python tests/privacy_guard.py --message F  a commit message file (commit-msg hook)
  python tests/privacy_guard.py --install-hooks   set up both hooks in .git/hooks

Exit code 0 = clean (or no site.json on this computer), 1 = found something."""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SITE = os.path.join(ROOT, "app", "data", "site.json")


def patterns(site):
    """[(kind, compiled regex)] from the site details."""
    out = []
    url = str(site.get("sis_url") or "").strip()
    if url:
        out.append(("SIS web address", re.compile(re.escape(url.rstrip("/")), re.I)))
        account = url.rstrip("/").rsplit("/", 1)[-1]
        if len(account) >= 5 and "." not in account:
            out.append(("SIS account name", re.compile(r"(?<![a-z0-9])" + re.escape(account) + r"(?![a-z0-9])", re.I)))
    for i, name in enumerate(site.get("ordering_physicians") or [], 1):
        if not isinstance(name, str) or "," not in name:
            continue
        last, first = (p.strip() for p in name.split(",", 1))
        first = (first.split() or [""])[0]
        if len(last) < 2 or len(first) < 2:
            continue
        L, F = re.escape(last), re.escape(first)
        out.append((f"ordering physician #{i}",
                    re.compile(rf"\b{L}\b\W{{1,5}}\b{F}\b|\b{F}\b\s+\b{L}\b", re.I)))
    for i, word in enumerate(site.get("private_words") or [], 1):
        word = str(word).strip()
        if len(word) >= 3:
            out.append((f"private word #{i}", re.compile(r"(?<!\w)" + re.escape(word) + r"(?!\w)", re.I)))
    return out


def scan_text(text, pats):
    """[(line number, kind)] for every match."""
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        for kind, rx in pats:
            if rx.search(line):
                hits.append((n, kind))
    return hits


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True).stdout


def _decode(raw):
    if b"\0" in raw:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def files_to_scan(staged):
    """[(label, text)]: staged blobs, or every tracked file (committed and working copy)."""
    out = []
    if staged:
        names = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").decode("utf-8").split("\0")
        for f in filter(None, names):
            text = _decode(_git("show", ":" + f))
            if text is not None:
                out.append((f + " (staged)", text))
        return out
    names = _git("ls-files", "-z").decode("utf-8").split("\0")
    if not any(names):                       # no git (e.g. an unzipped release): walk the folder
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", "data", "__pycache__")]
            names += [os.path.relpath(os.path.join(base, f), ROOT) for f in files]
    for f in filter(None, names):
        path = os.path.join(ROOT, f)
        if os.path.isfile(path):
            text = _decode(open(path, "rb").read())
            if text is not None:
                out.append((f, text))
    return out


HOOKS = {
    "pre-commit": 'exec python -I tests/privacy_guard.py --staged\n',
    "commit-msg": 'exec python -I tests/privacy_guard.py --message "$1"\n',
}


def install_hooks():
    """Write the two git hooks, so every commit (files and message) is checked."""
    folder = os.path.join(ROOT, ".git", "hooks")
    if not os.path.isdir(folder):
        print("privacy guard: no .git folder here, hooks not installed")
        return 1
    for name, command in HOOKS.items():
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("#!/bin/sh\n# Privacy guard: block this center's details (app/data/site.json).\n" + command)
        os.chmod(path, 0o755)
    print("privacy guard: hooks installed (pre-commit, commit-msg)")
    return 0


def main(argv):
    if "--install-hooks" in argv:
        return install_hooks()
    if not os.path.isfile(SITE):
        print("privacy guard: no app/data/site.json on this computer, nothing to check against")
        return 0
    try:
        site = json.load(open(SITE, encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"privacy guard: app/data/site.json could not be read ({e})")
        return 1
    pats = patterns(site)
    if "--message" in argv:
        path = argv[argv.index("--message") + 1]
        items = [("commit message", open(path, encoding="utf-8", errors="replace").read())]
    else:
        items = files_to_scan("--staged" in argv)
    found = [(label, n, kind) for label, text in items for n, kind in scan_text(text, pats)]
    for label, n, kind in found:
        print(f"privacy guard: {label} line {n}: {kind} from site.json")
    if found:
        print("privacy guard: BLOCKED. Replace these with made-up values; the real ones belong only in app/data/site.json.")
        return 1
    print(f"privacy guard: clean ({len(items)} item(s), {len(pats)} value(s) checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
