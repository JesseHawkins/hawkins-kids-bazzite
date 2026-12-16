"""Offline test of admin/kidpc-credits.py (#96, #97). Run: python3 -I ansible/tests/test_credits_admin.py"""
import datetime as dt
import importlib.util
import json
import os
import pathlib
import tempfile
import types

ROOT = pathlib.Path(__file__).resolve().parents[2]
os.environ["KIDPC_CREDITS_DATA"] = os.path.join(tempfile.mkdtemp(), "parents.json")
spec = importlib.util.spec_from_file_location("kc", ROOT / "admin" / "kidpc-credits.py")
kc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kc)
kc.push = lambda d=None, quiet=False: 0          # never touch the PCs from a test


class FixedDate(dt.date):                         # the test dates are fixed, so "today" must be too
    @classmethod
    def today(cls):
        return cls(2026, 12, 15)


kc.dt = types.SimpleNamespace(date=FixedDate, datetime=dt.datetime, timedelta=dt.timedelta)
applied = []
kc.apply_schedule_now = lambda: applied.append(1)  # never start the real schedule job

cal_dir = pathlib.Path(tempfile.mkdtemp())
os.environ["HAWKINS_CALENDARS"] = str(cal_dir)
(cal_dir / "kids.txt").write_text("leo: elem\nruby: elem\njuno: middle   # older kid, other school\n")
(cal_dir / "elem.txt").write_text("# x\nout of school: 2026-12-19 to 2027-01-03   # winter break\nout of school: 2027-01-18  # MLK Day\n")
(cal_dir / "middle.txt").write_text("out of school: 2026-12-16\n")

kc.main(["award", "leo", "30", "Room", "cleaned", "--by", "Dad"])
kc.main(["award", "all", "15"])
kc.main(["day", "ruby", "2026-12-16", "sick", "fever"])
kc.main(["day", "all", "2026-12-17", "free"])
kc.main(["sale", "--meter", "pc", "--rate", "0.5", "--match", "app=krita", "--from", "2026-12-14", "story", "art"])
d = json.load(open(os.environ["KIDPC_CREDITS_DATA"]))
assert [a["user"] for a in d["awards"]] == ["leo", "leo", "ruby", "juno"] and d["awards"][0]["seconds"] == 1800
assert d["awards"][0]["by"] == "Dad" and d["awards"][0]["note"] == "Room cleaned"
assert len({a["id"] for a in d["awards"]}) == 4, "unique ids"
assert d["user_days"]["ruby"]["2026-12-16"]["kind"] == "sick" and d["days"]["2026-12-17"]["kind"] == "free"
assert d["sales"][0]["to"] == "2026-12-20" and d["sales"][0]["users"] == ["*"]
assert oct(os.stat(os.environ["KIDPC_CREDITS_DATA"]).st_mode & 0o777) == "0o600"
inp = kc.build_inputs(d, dt.date(2026, 12, 15), "leo")
off = inp["offdays"]
assert off["2026-12-19"] == "winter break" and off["2027-01-03"] == "winter break", off
assert off["2027-01-18"] == "MLK Day" and "2026-12-18" not in off and len(off) == 17, len(off)
assert kc.build_inputs(d, dt.date(2026, 12, 15), "juno")["offdays"] == {"2026-12-16": "no school"}, "per school"
assert "next day off: 2026-12-19 (winter break)" in kc.next_off("ruby", dt.date(2026, 12, 15))
assert inp["user_days"]["ruby"]["2026-12-16"]["kind"] == "sick" and inp["sales"][0]["match"] == {"app": "krita"}
inp = kc.build_inputs(d, dt.date(2027, 1, 30), "leo")
assert inp["sales"] == [] and inp["days"] == {}, "old days and sales drop out"
for bad in (["award", "leo", "0"], ["award", "bob", "10"], ["sale", "--meter", "fun", "--rate", "2", "--match", "app=x", "n"]):
    try:
        kc.main(bad)
    except SystemExit as e:
        assert e.code not in (0, None)
        continue
    raise SystemExit("FAIL: accepted " + " ".join(bad))
assert applied == [], "a day in the future does not re-apply the schedule"
kc.main(["day", "juno", "today", "sick"])
assert applied == [1], "a day set for today re-applies the schedule now"
kc.main(["award", "guest", "10"])
d = json.load(open(os.environ["KIDPC_CREDITS_DATA"]))
assert d["awards"][-1]["user"] == "guest", "guest by name"
assert "guest" not in kc.kids("all"), "all is the kids only"
print("credits admin tests: PASS")
