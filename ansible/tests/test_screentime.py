"""Offline test of files/hawkins-screentime.py. Run: python3 -I ansible/tests/test_screentime.py"""
import importlib.util
import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("st", ROOT / "files" / "hawkins-screentime.py")
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)

W = st.parse_window("1615-1930")  # (975, 1170), allowance 11700 s
assert W == (975, 1170) and st.parse_window(None) is None and st.parse_window("") is None
for bad in ("1930-1615", "2500-2600", "16:15-19:30", "1615"):
    try:
        st.parse_window(bad)
    except ValueError:
        continue
    raise SystemExit("not rejected: " + bad)

m = lambda h, mi: h * 60 + mi  # noqa: E731
# before the window: kill (left 0), not opened
assert st.decide(m(9, 0), W, 11700, False, False) == (0, False)
assert st.decide(m(9, 0), W, 0, False, False) == (None, False)          # already 0: no change
# first minute inside: grant the full allowance once
assert st.decide(m(16, 15), W, 0, False, False) == (11700, True)
assert st.decide(m(16, 16), W, 11700, False, True) == (None, True)
# booted late (18:00): grant only what the window has left (90 min)
assert st.decide(m(18, 0), W, 0, False, False) == (5400, True)
# allowance used up inside the window: stays 0, never reopened
assert st.decide(m(17, 0), W, 0, False, True) == (None, True)
# game starts late (idle until 19:00, left still 9000): cap to 30 min so warnings line up
assert st.decide(m(19, 0), W, 9000, True, True) == (1800, True)
assert st.decide(m(19, 0), W, 9000, False, True) == (None, True)         # idle: no popup spam
assert st.decide(m(19, 0), W, 1850, True, True) == (None, True)          # within slack: leave alone
# at the end and after: kill, stay closed
assert st.decide(m(19, 30), W, 600, True, True) == (0, True)
assert st.decide(m(22, 0), W, 11700, False, False) == (0, False)
# a day without games
assert st.decide(m(17, 0), None, 500, True, False) == (0, False)

# end to end with a fake timekpra and a fixed clock
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    fake = d / "timekpra"
    fake.write_text('#!/bin/bash\nS=%s/left\nif [ "$1" = --userinfo ]; then echo "PLAYTIME_LEFT_DAY: $(cat $S)"; '
                    'echo "ACTUAL_ACTIVE_PLAYTIME_ACTIVITY_COUNT: $(cat %s/run)"; '
                    'else echo "$@" >> %s/calls; echo "$4" > $S; fi\n' % (d, d, d))
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    (d / "left").write_text("11700\n"); (d / "run").write_text("0\n")
    (d / "conf.json").write_text(json.dumps({"users": {"leo": {"1": "1615-1930"}}}))
    st.CONF, st.STATE_DIR, st.TIMEKPRA = str(d / "conf.json"), str(d / "state"), str(fake)
    st.CREDITS_CONF = str(d / "none.json")
    mon = lambda h, mi: datetime(2026, 12, 7, h, mi)  # a Monday  # noqa: E731
    assert st.run(mon(9, 0)) == 0 and (d / "left").read_text().strip() == "0"           # killed before the window
    assert st.run(mon(16, 14)) == 0 and (d / "left").read_text().strip() == "0"
    assert st.run(mon(16, 15)) == 0 and (d / "left").read_text().strip() == "11700"     # opens on the minute
    (d / "left").write_text("0\n")                                                    # kid used it all
    assert st.run(mon(17, 0)) == 0 and (d / "left").read_text().strip() == "0"         # not reopened
    assert st.run(mon(19, 30)) == 0 and (d / "left").read_text().strip() == "0"
    assert st.run(datetime(2026, 12, 8, 16, 15)) == 0                                 # Tuesday: no window in conf
    calls = (d / "calls").read_text().splitlines()
    assert calls[0].endswith("= 0") and calls[1].endswith("= 11700"), calls
    # a user the credit engine enforces is skipped (no fight over game time)
    (d / "credits.json").write_text(json.dumps({"enforce_users": ["leo"]}))
    st.CREDITS_CONF = str(d / "credits.json")
    n = len(calls)
    (d / "left").write_text("500\n")
    assert st.run(mon(9, 0)) == 0 and (d / "left").read_text().strip() == "500", "skipped user touched"
    assert len((d / "calls").read_text().splitlines()) == n
    # go-live (#99): mode enforce with no enforce_users skips every user too
    (d / "credits.json").write_text(json.dumps({"mode": "enforce", "enforce_users": []}))
    assert st.run(mon(16, 15)) == 0 and (d / "left").read_text().strip() == "500", "enforce mode: user touched"
    assert len((d / "calls").read_text().splitlines()) == n
    # observe mode with no enforce_users: screentime works as before
    (d / "credits.json").write_text(json.dumps({"mode": "observe", "enforce_users": []}))
    (d / "left").write_text("0\n")
    assert st.run(mon(16, 15)) == 0 and (d / "left").read_text().strip() == "11700", "observe mode: window not opened"
print("screentime: PASS")
