"""Offline test of ansible/files/hawkins-evidence.py and the guard hook (#113). Run: python3 -I ansible/tests/test_evidence.py"""
import datetime as dt
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import pwd
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
tmp = tempfile.mkdtemp()
os.environ["HAWKINS_EVIDENCE_VAR"] = os.path.join(tmp, "ev")
os.environ["HAWKINS_CREDITS_CONF"] = os.path.join(tmp, "credits.json")
me = pwd.getpwuid(os.getuid()).pw_name
json.dump({"users": ["nobody-here", me]}, open(os.environ["HAWKINS_CREDITS_CONF"], "w"))


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


ev = load("ev", ROOT / "files/hawkins-evidence.py")
shots = []


def cap(user, uid, dest):
    shots.append((user, dest))
    open(dest, "wb").write(b"png")
    return None


t = dt.datetime(2026, 12, 16, 16, 30)
ev.main([me, "blocked", "x"], t, ok=lambda u: False, cap=cap)
assert shots == [], "locked or no session: no picture"
ev.main([me, "blocked casino.example (gambling)"], t, ok=lambda u: True, cap=cap)
assert len(shots) == 1 and shots[0][1].endswith("163000-%s.png" % me), shots
day = os.path.join(tmp, "ev", "2026-12-16")
txt = open(shots[0][1][:-4] + ".txt").read()
assert "blocked casino.example (gambling)" in txt and oct(os.stat(shots[0][1][:-4] + ".txt").st_mode & 0o777) == "0o600"
assert oct(os.stat(os.path.join(tmp, "ev")).st_mode & 0o777) == "0o700" and oct(os.stat(day).st_mode & 0o777) == "0o700"
ev.main([me, "again"], t + dt.timedelta(seconds=60), ok=lambda u: True, cap=cap)
assert len(shots) == 1, "one per 2 minutes"
for i in range(40):
    ev.main([me, "many"], t + dt.timedelta(minutes=3 * (i + 1)), ok=lambda u: True, cap=cap)
assert len(shots) == 30, "30 a day: %d" % len(shots)
# @seat picks the tracked user at the screen; unknown users are skipped
shots.clear()
ev.main(["@seat", "proxy"], dt.datetime(2026, 12, 17, 9, 0), ok=lambda u: u == me, cap=cap)
assert len(shots) == 1 and shots[0][0] == me, shots
ev.main(["@seat", "proxy"], dt.datetime(2026, 12, 17, 9, 5), ok=lambda u: False, cap=cap)
assert len(shots) == 1
# 7 days kept
ev.main([me, "later"], dt.datetime(2026, 12, 24, 9, 0), ok=lambda u: True, cap=cap)
assert not os.path.exists(day) and os.path.exists(os.path.join(tmp, "ev", "2026-12-17")), os.listdir(os.path.join(tmp, "ev"))

# guard hook: picture taken for the named user, line added; skipped capture adds nothing
os.environ["HAWKINS_GUARD_CONF"] = os.path.join(tmp, "g.json")
g = load("guard", ROOT / "files/hawkins-guard.py")
alerts = [{"title": "leo: Firefox VPN or account", "body": "VPN on", "evidence": ["leo"], "reason": "VPN on"},
          {"title": "kidpc-leo: Firefox policy restored", "body": "changed", "evidence": ["@seat"], "reason": "policy"},
          {"title": "other", "body": "b"}]
calls = []
g.take_evidence(alerts, run=lambda argv: calls.append(argv) or ("/var/lib/hawkins-evidence/2026-12-16/163000-guest.png"
                                                                 if argv[1] == "@seat" else "skipped: locked"))
assert calls == [[g.EVIDENCE_BIN, "leo", "VPN on"], [g.EVIDENCE_BIN, "@seat", "policy"]], calls
assert alerts[0]["body"] == "VPN on" and "evidence" not in alerts[0] and "reason" not in alerts[0], alerts[0]
assert alerts[1]["body"].endswith("Screenshot saved on the PC (guest), kept 7 days."), alerts[1]
assert alerts[2] == {"title": "other", "body": "b"}
print("evidence: PASS")
