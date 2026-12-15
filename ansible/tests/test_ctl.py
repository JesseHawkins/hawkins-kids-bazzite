"""Offline test of admin/kidpc-ctl.py (#96). Run: python3 -I ansible/tests/test_ctl.py"""
import datetime as dt
import importlib.util
import json
import os
import pathlib
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
tmp = tempfile.mkdtemp()
os.environ["KIDPC_CREDITS_DATA"] = os.path.join(tmp, "parents.json")
os.environ["KIDPC_CTL_STATE"] = os.path.join(tmp, "ctl-state.json")
os.environ["HAWKINS_CALENDARS"] = str(ROOT / "ansible/calendars.example")
spec = importlib.util.spec_from_file_location("ctl", ROOT / "admin" / "kidpc-ctl.py")
ctl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ctl)
ctl.kc.push = lambda d=None, quiet=False: print("kidpc-juno: not reachable, the next push catches up") or 0
ctl.kc.apply_schedule_now = lambda: print("schedule: applying now (about a minute)")  # never start the real job

T = dt.date(2026, 12, 15)
assert ctl.parse("award leo 30 room cleaned", T) == ["award", "leo", "30", "room", "cleaned"]
assert ctl.parse("+15 Ruby", T) == ["award", "ruby", "15"]
assert ctl.parse("Sick leo", T) == ["day", "leo", "2026-12-15", "sick"]
assert ctl.parse("free all tomorrow", T) == ["day", "all", "2026-12-16", "free"]
assert ctl.parse("clear juno 2026-12-24", T) == ["day", "juno", "2026-12-24", "clear"]
assert ctl.parse(" status ", T) == ["status"]
assert ctl.parse("offday all snow day", T) == ["day", "all", "2026-12-15", "offday", "snow", "day"]
assert ctl.parse("sick leo tomorrow flu", T) == ["day", "leo", "2026-12-16", "sick", "flu"]
for bad in ("clear leo oops", "sick"):
    try:
        ctl.parse(bad, T)
        raise AssertionError(bad)
    except ValueError:
        pass
assert ctl.parse("no leo", T) == ["message", "leo", "Not this time. You can ask again another day."]
assert ctl.parse("No ruby after dinner", T) == ["message", "ruby", "after dinner"]
assert ctl.parse("+15 leo Yes to your ask.", T) == ["award", "leo", "15", "Yes", "to", "your", "ask."]
for bad in ("", "award leo", "award leo ten", "sick", "sick leo tomorow", "sick leo 12/16", "rm -rf /", "clear leo oops"):
    try:
        ctl.parse(bad, T)
    except ValueError:
        continue
    raise SystemExit("FAIL: accepted %r" % bad)

r = ctl.execute("award leo 30 room cleaned")
assert r.startswith("Done: award 30 min for leo") and "juno off or not reachable" in r, r
assert ctl.execute("award bob 30").startswith("Not done: unknown kid"), "kid names checked"
assert ctl.execute("award leo 999").startswith("Not done: minutes must be"), "minutes checked"
assert ctl.execute("sick ruby").startswith("Done: ruby %s: sick" % dt.date.today().isoformat())
assert ctl.execute("; reboot").startswith("Not done: unknown command")
assert "award KID|all MINUTES" in ctl.execute("help")
d = json.load(open(os.environ["KIDPC_CREDITS_DATA"]))
assert len(d["awards"]) == 1 and d["awards"][0]["seconds"] == 1800 and d["awards"][0]["note"] == "room cleaned"

sent = []
ctl.post = lambda env, title, body, prio=2: sent.append((title, body))
state, now = {}, time.time()
assert ctl.handle({}, {"event": "keepalive", "id": "k1"}, state, now) is None
assert ctl.handle({}, {"event": "message", "id": "m1", "time": now - 5, "message": "+15 juno"}, state, now).startswith("Done")
assert ctl.handle({}, {"event": "message", "id": "m1", "time": now - 5, "message": "+15 juno"}, state, now) is None, "replay"
assert ctl.handle({}, {"event": "message", "id": "m2", "time": now - 700, "message": "+15 juno"}, state, now) is None, "old"
assert json.load(open(os.environ["KIDPC_CTL_STATE"]))["last_id"] == "m2" and len(sent) == 1, sent
d = json.load(open(os.environ["KIDPC_CREDITS_DATA"]))
assert [a["user"] for a in d["awards"]] == ["leo", "juno"], d["awards"]
assert ctl.execute("no juno").startswith("Done: message for juno")
d = json.load(open(os.environ["KIDPC_CREDITS_DATA"]))
assert d["messages"][-1]["user"] == "juno" and "Not this time" in d["messages"][-1]["text"]
# apply N: only stored weekly-report proposals run, once, within a week
assert ctl.parse("Apply 2", T) == ["apply", 2]
assert ctl.execute("apply 1", T).startswith("Not done: no weekly report proposals")
json.dump({"week_end": "2026-12-20", "items": [{"n": 1, "text": "Half PC TIME for Art apps", "argv": [
    "sale", "--meter", "pc", "--rate", "0.5", "--match", "app=krita|pinta", "--from", "2026-12-21", "--to", "2026-12-27",
    "Half PC TIME: Art"]}], "applied": []}, open(ctl.PROPOSALS, "w"))
assert ctl.execute("apply 2", dt.date(2026, 12, 20)) == "Not done: no proposal 2 this week"
assert ctl.execute("apply 1", dt.date(2026, 12, 20)) == "Done: Half PC TIME for Art apps"
assert ctl.execute("apply 1", dt.date(2026, 12, 20)).startswith("Already applied")
assert "more than a week old" in ctl.execute("apply 1", dt.date(2027, 1, 5))
d = json.load(open(os.environ["KIDPC_CREDITS_DATA"]))
assert len(d["sales"]) == 1 and d["sales"][0]["match"] == {"app": "krita|pinta"} and d["sales"][0]["from"] == "2026-12-21", d["sales"]
try:
    ctl.parse("apply 1; rm", T)
    raise AssertionError("apply takes one number")
except ValueError:
    pass
print("ctl tests: PASS")
