"""This center's own details, kept out of git: app/data/site.json.

  {
    "sis_url": "https://...",
    "ordering_physicians": ["Last, First", ...]
  }

app/site.example.json shows the format with made-up values. A missing or
unreadable file is not fatal: the URL box starts empty and no ordering
physicians are filtered out; the startup log says what to do."""
import json
import os
import re

SITE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "site.json")


def load_site(path=SITE_PATH):
    """(details, problem). problem is None when the file was read."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}, "missing"
    except (OSError, ValueError) as e:
        return {}, f"could not be read ({e})"
    if not isinstance(data, dict):
        return {}, "could not be read (not a JSON object)"
    return data, None


def physician_pairs(names):
    """["Last, First", ...] -> {("last", "first"), ...}, compared the way
    reading._is_ordering_physician compares a name read from a report."""
    pairs = set()
    for name in names or []:
        if not isinstance(name, str) or "," not in name:
            continue
        last, first = name.split(",", 1)
        bits = [re.sub(r"[^a-z]", "", (part.lower().split() or [""])[0]) for part in (last, first)]
        if all(bits):
            pairs.add(tuple(bits))
    return pairs


SITE, SITE_PROBLEM = load_site()
SIS_URL = str(SITE.get("sis_url") or "").strip()
ORDERING_PHYSICIANS = physician_pairs(SITE.get("ordering_physicians"))
