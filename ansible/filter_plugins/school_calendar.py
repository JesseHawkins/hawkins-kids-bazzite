"""School calendars: which days each kid is out of school (#97).

One calendar file per school, plus a map of kid to school, in local/calendars/ (gitignored: which
school the kids go to stays out of the public repo). Examples: ansible/calendars.example/.

  local/calendars/kids.txt        one line per kid:      leo: elementary
  local/calendars/<school>.txt    one rule per line:     out of school: 2026-12-19 to 2027-01-03   # winter break
                                                         out of school: 2027-02-15                 # Presidents Day
Every date a calendar does not list is a school day (weekends are handled by the weekday schedules).
A kid with no school, or a school with no file, gets every day as a school day (the stricter rules)
and a warning on stderr. Set HAWKINS_CALENDARS to use another folder (tests do).

A day a parent sets (kidpc-credits.py day, or the phone) wins over the calendar: sick, offday and free
give the out-of-school schedule, school gives the in-school one. Per-kid days win over all-kid days.
File: local/credits/parents.json (KIDPC_CREDITS_DATA overrides it).

Used by: timekpr.yml (filter kid_school_schedule), admin/kidpc-webgames-dns.py,
admin/kidpc-credits.py, admin/kidpc-usage-snapshot.py.
"""
import json
import os
import pathlib
import re
import sys
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[2]
_RULE = re.compile(
    r"^out of school:\s*(\d{4}-\d{2}-\d{2})(?:\s+to\s+(\d{4}-\d{2}-\d{2}))?\s*$", re.IGNORECASE
)
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


PARENT_SETS = {"sick": "out_of_school", "offday": "out_of_school", "free": "out_of_school", "school": "in_school"}


def parents_file():
    return pathlib.Path(os.environ.get("KIDPC_CREDITS_DATA") or ROOT / "local" / "credits" / "parents.json")


def parent_day(kid, day, path=None):
    """Kind a parent set for this kid on day (sick, free, offday, school), or None."""
    try:
        d = json.loads(pathlib.Path(path or parents_file()).read_text())
    except (OSError, ValueError):
        return None
    iso = _day(day).isoformat()
    for book in (((d.get("user_days") or {}).get(kid)) or {}, d.get("days") or {}):
        kind = (book.get(iso) or {}).get("kind")
        if kind:
            return kind
    return None


def calendar_dir():
    return pathlib.Path(os.environ.get("HAWKINS_CALENDARS") or ROOT / "local" / "calendars")


def school_rules(text):
    """[(start, end, note), ...]; raise ValueError with the line number on a bad rule."""
    out = []
    for n, raw in enumerate(text.splitlines(), 1):
        body, _, note = raw.partition("#")
        line = body.strip()
        if not line:
            continue
        m = _RULE.match(line)
        if not m:
            raise ValueError("line %d: cannot read %r" % (n, raw.strip()))
        try:
            a = date.fromisoformat(m.group(1))
            b = date.fromisoformat(m.group(2) or m.group(1))
        except ValueError as err:
            raise ValueError("line %d: %s" % (n, err)) from err
        if b < a:
            raise ValueError("line %d: end date is before start date" % n)
        out.append((a, b, note.strip()))
    return out


def school_ranges(text):
    """[(start, end), ...]; raise ValueError with the line number on a bad rule."""
    return [(a, b) for a, b, _ in school_rules(text)]


def _day(day):
    if day is None:
        return date.today()
    return date.fromisoformat(day) if isinstance(day, str) else day


def school_schedule(text, day=None):
    """'in_school' or 'out_of_school' for day (a date or YYYY-MM-DD; default today)."""
    day = _day(day)
    return "out_of_school" if any(a <= day <= b for a, b in school_ranges(text)) else "in_school"


def off_days(text, first, last):
    """{YYYY-MM-DD: note} for every out-of-school date from first to last."""
    notes = {}
    for a, b, note in school_rules(text):
        d = max(a, first)
        while d <= min(b, last):
            notes[d.isoformat()] = note or "no school"
            d += timedelta(days=1)
    return notes


def kid_schools(text):
    """{kid: school} from kids.txt; raise ValueError with the line number on a bad line."""
    out = {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        kid, sep, school = (p.strip().lower() for p in line.partition(":"))
        if not sep or not _NAME.match(kid) or not _NAME.match(school):
            raise ValueError("kids.txt line %d: want 'kid: school', got %r" % (n, raw.strip()))
        out[kid] = school
    return out


def _warn(msg):
    print("school calendar: %s; every day counts as a school day" % msg, file=sys.stderr)


def kid_calendar(kid, cal_dir=None):
    """(school or None, calendar text) for a kid. Missing pieces: (None or school, '') and a warning.

    A file that exists but does not parse raises ValueError: a typo must not silently drop a break.
    """
    d = pathlib.Path(cal_dir) if cal_dir else calendar_dir()
    try:
        schools = kid_schools((d / "kids.txt").read_text())
    except FileNotFoundError:
        _warn("no %s" % (d / "kids.txt"))
        return None, ""
    school = schools.get(kid)
    if not school:
        _warn("%s has no school in %s" % (kid, d / "kids.txt"))
        return None, ""
    try:
        text = (d / (school + ".txt")).read_text()
    except FileNotFoundError:
        _warn("no calendar file %s for %s" % (d / (school + ".txt"), kid))
        return school, ""
    try:
        school_rules(text)
    except ValueError as err:
        raise ValueError("%s: %s" % (d / (school + ".txt"), err)) from err
    return school, text


def kid_school_schedule(kid, day=None):
    """Ansible filter: 'in_school' or 'out_of_school' for this kid on day (default today).

    A day a parent set wins; otherwise the kid's school calendar.
    """
    day = _day(day)
    kind = parent_day(kid, day)
    if kind in PARENT_SETS:
        return PARENT_SETS[kind]
    return school_schedule(kid_calendar(kid)[1], day)


class FilterModule:
    def filters(self):
        return {"school_schedule": school_schedule, "kid_school_schedule": kid_school_schedule}
