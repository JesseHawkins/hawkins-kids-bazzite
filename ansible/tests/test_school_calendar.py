"""Offline test of filter_plugins/school_calendar.py (#97). Run: python3 -I ansible/tests/test_school_calendar.py"""
import contextlib
import io
import os
import pathlib
import sys
import tempfile
from datetime import date

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "filter_plugins"))
import school_calendar as sc  # noqa: E402
os.environ["KIDPC_CREDITS_DATA"] = "/nonexistent/parents.json"   # never read the real parent days

TEXT = "# note\nout of school: 2026-12-19 to 2027-01-03   # winter\nOut Of School: 2027-02-15\n"
CASES = [("2026-12-18", "in_school"), ("2026-12-19", "out_of_school"), ("2027-01-03", "out_of_school"),
         ("2027-01-04", "in_school"), ("2027-02-15", "out_of_school"), ("2027-02-16", "in_school")]
for day, want in CASES:
    assert sc.school_schedule(TEXT, day) == want, (day, want)
assert sc.school_schedule("", "2026-12-25") == "in_school"
for bad in ("out of school: 2026-13-01", "out of school: 2027-01-03 to 2026-12-19",
            "school break 2026-12-19", "out of school: 2026-12-19 until 2027-01-03"):
    try:
        sc.school_ranges(bad)
    except ValueError:
        continue
    raise SystemExit("not rejected: " + bad)
off = sc.off_days(TEXT, date(2026, 12, 30), date(2027, 3, 1))
assert off == {"2026-12-30": "winter", "2026-12-31": "winter", "2027-01-01": "winter", "2027-01-02": "winter",
               "2027-01-03": "winter", "2027-02-15": "no school"}, off

# Per kid: two schools, and every way the files can be missing or wrong.
d = pathlib.Path(tempfile.mkdtemp())
err = io.StringIO()
with contextlib.redirect_stderr(err):
    assert sc.kid_calendar("leo", d) == (None, ""), "no kids.txt: school day"
    (d / "kids.txt").write_text("# map\nleo: elem\nRuby : Elem   # case and spaces\njuno: middle\n")
    assert sc.kid_calendar("bob", d) == (None, ""), "kid not listed: school day"
    assert sc.kid_calendar("juno", d) == ("middle", ""), "no file for the school: school day"
assert err.getvalue().count("every day counts as a school day") == 3, err.getvalue()
(d / "elem.txt").write_text(TEXT)
(d / "middle.txt").write_text("out of school: 2026-12-21 to 2027-01-01  # break\n")
assert sc.kid_calendar("ruby", d) == ("elem", TEXT)
os.environ["HAWKINS_CALENDARS"] = str(d)
assert sc.kid_school_schedule("leo", "2026-12-19") == "out_of_school"
assert sc.kid_school_schedule("juno", "2026-12-19") == "in_school", "other school, other dates"
assert sc.kid_school_schedule("juno", "2026-12-21") == "out_of_school"
(d / "middle.txt").write_text("out of school: 2026-12-21 till 2027-01-01\n")
try:
    sc.kid_calendar("juno", d)
    raise SystemExit("a calendar with a typo must fail loudly")
except ValueError as e:
    assert "middle.txt: line 1" in str(e), e
# A day a parent set wins over the calendar; per kid wins over all kids.
pf = d / "parents.json"
pf.write_text('{"user_days": {"leo": {"2026-12-15": {"kind": "sick"}, "2026-12-19": {"kind": "school"}}},'
              ' "days": {"2026-12-16": {"kind": "offday"}, "2026-12-15": {"kind": "school"}}}')
os.environ["KIDPC_CREDITS_DATA"] = str(pf)
assert sc.parent_day("leo", "2026-12-15") == "sick" and sc.parent_day("ruby", "2026-12-15") == "school"
assert sc.kid_school_schedule("leo", "2026-12-15") == "out_of_school", "sick day: no-school schedule"
assert sc.kid_school_schedule("ruby", "2026-12-15") == "in_school"
assert sc.kid_school_schedule("ruby", "2026-12-16") == "out_of_school", "snow day for all"
assert sc.kid_school_schedule("leo", "2026-12-19") == "in_school", "forced school day beats the break"
assert sc.kid_school_schedule("ruby", "2026-12-19") == "out_of_school", "calendar when no parent day"
pf.write_text("not json")
assert sc.kid_school_schedule("leo", "2026-12-15") == "in_school", "broken parents file: calendar only"
os.environ["KIDPC_CREDITS_DATA"] = str(d / "missing.json")
for bad in ("leo elem", "leo: ", ": elem", "leo: el/../x"):
    try:
        sc.kid_schools(bad)
    except ValueError:
        continue
    raise SystemExit("kids.txt line not rejected: " + bad)

# The shipped examples, and the real calendars when this runs on homelab, must parse.
for folder in [HERE / "calendars.example", HERE.parent / "local" / "calendars"]:
    if (folder / "kids.txt").exists():
        for kid, school in sc.kid_schools((folder / "kids.txt").read_text()).items():
            assert sc.kid_calendar(kid, folder)[1], "%s: no calendar for %s (%s)" % (folder, kid, school)
print("school calendar: PASS")
