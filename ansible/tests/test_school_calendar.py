"""Offline test of filter_plugins/school_calendar.py. Run: python3 -I ansible/tests/test_school_calendar.py"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "filter_plugins"))
from school_calendar import school_ranges, school_schedule  # noqa: E402

TEXT = "# note\nout of school: 2026-12-19 to 2027-01-03   # winter\nOut Of School: 2027-02-15\n"
CASES = [("2026-12-18", "in_school"), ("2026-12-19", "out_of_school"), ("2027-01-03", "out_of_school"),
         ("2027-01-04", "in_school"), ("2027-02-15", "out_of_school"), ("2027-02-16", "in_school")]
for day, want in CASES:
    assert school_schedule(TEXT, day) == want, (day, want)
assert school_schedule("", "2026-12-25") == "in_school"
for bad in ("out of school: 2026-13-01", "out of school: 2027-01-03 to 2026-12-19",
            "school break 2026-12-19", "out of school: 2026-12-19 until 2027-01-03"):
    try:
        school_ranges(bad)
    except ValueError:
        continue
    raise SystemExit("not rejected: " + bad)
real = (pathlib.Path(__file__).resolve().parents[1] / "school-calendar.txt").read_text()
school_ranges(real)  # the shipped file must parse
print("school calendar: PASS")
