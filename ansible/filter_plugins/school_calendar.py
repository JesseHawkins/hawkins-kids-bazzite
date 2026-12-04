"""Pick the Timekpr schedule for a day from ansible/school-calendar.txt.

Syntax (one rule per line, # starts a note):
    out of school: 2026-12-19 to 2027-01-03
    out of school: 2027-02-15
Everything not listed is in school.
"""
import re
from datetime import date

_RULE = re.compile(
    r"^out of school:\s*(\d{4}-\d{2}-\d{2})(?:\s+to\s+(\d{4}-\d{2}-\d{2}))?\s*$", re.IGNORECASE
)


def school_ranges(text):
    """Return [(start, end), ...] and raise ValueError with the line number on a bad rule."""
    out = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = _RULE.match(line)
        if not m:
            raise ValueError("school-calendar.txt line %d: cannot read %r" % (n, raw.strip()))
        try:
            a = date.fromisoformat(m.group(1))
            b = date.fromisoformat(m.group(2) or m.group(1))
        except ValueError as err:
            raise ValueError("school-calendar.txt line %d: %s" % (n, err)) from err
        if b < a:
            raise ValueError("school-calendar.txt line %d: end date is before start date" % n)
        out.append((a, b))
    return out


def school_schedule(text, day=None):
    """'in_school' or 'out_of_school' for day (a date or YYYY-MM-DD; default today)."""
    if day is None:
        day = date.today()
    elif isinstance(day, str):
        day = date.fromisoformat(day)
    return "out_of_school" if any(a <= day <= b for a, b in school_ranges(text)) else "in_school"


class FilterModule:
    def filters(self):
        return {"school_schedule": school_schedule}
