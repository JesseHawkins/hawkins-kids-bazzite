#!/usr/bin/env python3
"""Tests for ansible/files/hawkins-guard.py (#86). No PC touched: temp files only."""
import importlib.util
import json
import os
import pathlib
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("guard", HERE.parent / "files/hawkins-guard.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

# prefs.js parsing, with the real lines seen in Leo's profile on Dec 14.
prefs = g.read_prefs('user_pref("browser.ipProtection.enabled", true);\n'
                     'user_pref("browser.ipProtection.stateCache", "unauthenticated");\n'
                     'user_pref("browser.ipProtection.userEnableCount", 0);\n'
                     'user_pref("browser.uiCustomization.state", "{\\"a\\":[\\"b\\"]}");\n'
                     'user_pref("x.neg", -3);\n')
assert prefs["browser.ipProtection.enabled"] is True and prefs["x.neg"] == -3, prefs
assert prefs["browser.ipProtection.stateCache"] == "unauthenticated"
assert prefs["browser.uiCustomization.state"] == '{"a":["b"]}'

# VPN signals and alerts.
quiet = g.vpn_signals(prefs, False)
assert quiet == {"state": "unauthenticated", "enables": 0, "enabled_by_user": False, "account": False}, quiet
assert g.vpn_alerts("leo", "p", None, quiet) == []                       # first look, all quiet
assert g.vpn_alerts("leo", "p", quiet, quiet) == []
acct = dict(quiet, account=True)
assert len(g.vpn_alerts("leo", "p", quiet, acct)) == 1 and "Mozilla account" in g.vpn_alerts("leo", "p", quiet, acct)[0]
assert g.vpn_alerts("leo", "p", acct, acct) == []                       # once, not every minute
assert len(g.vpn_alerts("leo", "p", None, acct)) == 1                   # bad state on first look alerts
on = dict(quiet, state="active", enables=1)
msgs = g.vpn_alerts("leo", "p", quiet, on)
assert len(msgs) == 2 and "'active'" in msgs[0] and "turned on" in msgs[1], msgs
assert g.vpn_alerts("leo", "p", on, on) == []
assert g.vpn_alerts("leo", "p", None, dict(quiet, enables=4)) == []     # old count on first look: no alert

# Timekpr log: the real lines of Leo's Stick Fight attempt (Dec 14, 11:23).
log = """2026-12-14 11:23:10.898188: --- start working on users ---
2026-12-14 11:23:10.901947: get PlayTime for "leo", ena: True, acc: True, tim: -3
2026-12-14 11:23:10.901961: killing 3 PT processes for uid "1000"
2026-12-14 11:23:10.902021: --- end working on users (ela: 0:00:00.003835) ---
2026-12-14 11:23:10.902052: sending terminate signal to process 534186
2026-12-14 11:23:10.902485: sending terminate signal to process 534190
2026-12-14 11:23:10.902650: sending terminate signal to process 534189
2026-12-14 18:00:00.100000: killing 1 PT processes for uid "1000"
2026-12-14 18:00:00.200000: sending terminate signal to process 9999
""".splitlines()
kills = g.parse_kills(log)
assert kills == [("2026-12-14 11:23:10", 1000, [534186, 534190, 534189]), ("2026-12-14 18:00:00", 1000, [9999])], kills
start = time.mktime(time.strptime("2026-12-14 11:23:08", "%Y-%m-%d %H:%M:%S"))
jr = ["%.6f kidpc-leo steam[3262]: Adding process 534186 for gameID 674940" % start,
      "%.6f kidpc-leo steam[3262]: Adding process 534190 for gameID 674940" % start,
      "%.6f kidpc-leo steam[3262]: Game Recording - would start recording game 674940" % start]
starts = g.steam_starts(jr)
assert starts == {534186: (start, "674940"), 534190: (start, "674940")}, starts
to_epoch = lambda s: time.mktime(time.strptime(s, "%Y-%m-%d %H:%M:%S"))
out = g.kill_alerts(kills, starts, {"674940": "Stick Fight: The Game"}, {1000: "leo"}, to_epoch)
assert out[0][0] == "leo|674940" and out[0][1] == 3 and "tried to play Stick Fight" in out[0][2], out
assert "after 2 s" in out[0][3], out[0][3]
assert out[1][0] == "leo|other" and "Not a Steam game" in out[1][3], out[1]
late = {534186: (start - 3600, "674940")}
out = g.kill_alerts(kills[:1], late, {}, {1000: "leo"}, to_epoch)
assert out == [("leo|674940|end", 2, "leo: game time over", "Steam game 674940 was closed at 11:23 after 60 min: game time ended.")], out

# Policy restore and full run with temp paths (no ntfy: messages stay in the outbox).
with tempfile.TemporaryDirectory() as d:
    ref, live = os.path.join(d, "ref.json"), os.path.join(d, "pol", "policies.json")
    pathlib.Path(ref).write_text('{"policies": {"IPProtectionAvailable": false}}\n')
    alerts = []
    g.check_policy({"policy": os.path.join(d, "pol", "policies.json"), "reference": ref, "pc": "t"}, alerts)
    assert alerts == [] and not os.path.exists(os.path.join(d, "pol"))  # reference just written: wait
    old = time.time() - 600
    os.utime(ref, (old, old))
    conf = {"pc": "kidpc-test", "users": ["nobody-here"], "policy": live, "reference": ref}
    alerts = []
    g.check_policy(conf, alerts)
    assert pathlib.Path(live).read_text() == pathlib.Path(ref).read_text() and "missing" in alerts[0]["body"]
    alerts = []
    g.check_policy(conf, alerts)
    assert alerts == []                                                 # equal: nothing to do
    pathlib.Path(live).write_text("{}")
    g.check_policy(conf, alerts)
    assert "changed" in alerts[0]["body"] and alerts[0]["priority"] == 4

    pathlib.Path(live).write_text("{}")
    tk = os.path.join(d, "timekpr.log")
    pathlib.Path(tk).write_text(log[0] + "\n")
    cpath, spath = os.path.join(d, "guard.json"), os.path.join(d, "state", "s.json")
    pathlib.Path(cpath).write_text(json.dumps(conf))
    g.CONF, g.STATE, g.TIMEKPR_LOG, g.NTFY_ENV = cpath, spath, tk, os.path.join(d, "missing.env")
    g.CREDITS_PUBLIC = os.path.join(d, "no-credits")
    g.main()
    st = json.loads(pathlib.Path(spath).read_text())
    assert len(st["outbox"]) == 1 and st["outbox"][0]["title"] == "kidpc-test: Firefox policy restored", st
    assert st["timekpr"]["offset"] == len(log[0]) + 1                    # first run starts at the end
    with open(tk, "a") as f:
        f.write("\n".join(log[2:7]) + "\n")
    g.main()
    st = json.loads(pathlib.Path(spath).read_text())
    titles = [m["title"] for m in st["outbox"]]
    # uid 1000 is whoever has it on this machine; no Steam journal here, so "not a Steam game".
    assert len(titles) == 2 and titles[1].endswith(": game closed by Timekpr"), titles
    g.main()
    assert len(json.loads(pathlib.Path(spath).read_text())["outbox"]) == len(titles)  # no repeats

# --- fun credits (#94): engine stopped, watcher down ---
import datetime as _dt
with tempfile.TemporaryDirectory() as d:
    g.CREDITS_PUBLIC = d
    t0 = _dt.datetime(2026, 12, 15, 13, 0, tzinfo=_dt.timezone(_dt.timedelta(hours=-8)))
    def run(state, alerts, secs, ok=False, fresh=True, active=True, up=9999):
        upd = t0 + _dt.timedelta(seconds=secs - (10 if fresh else 900))
        pathlib.Path(d, "leo.json").write_text(json.dumps({"updated": upd.isoformat(), "awatcher_ok": ok}))
        g.check_credits({"pc": "kidpc-test", "users": ["leo", "guest"]}, state, alerts, t0.timestamp() + secs,
                        active=lambda u: active, restart=lambda u: restarts.append(u) or True, up=lambda: up)
    state, alerts, restarts = {}, [], []
    run(state, alerts, 0); run(state, alerts, 120)
    assert alerts == [] and restarts == [], "watcher grace"
    run(state, alerts, 180)
    assert restarts == ["leo"] and alerts[0]["title"] == "kidpc-test: activity watcher down for leo", alerts
    run(state, alerts, 400)
    assert restarts == ["leo", "leo"] and len(alerts) == 1, "restart again, but one alert an hour"
    run(state, alerts, 420, ok=True); run(state, alerts, 500)
    assert restarts == ["leo", "leo"], "watcher back: grace starts over"
    state, alerts, restarts = {}, [], []
    run(state, alerts, 0, active=False); run(state, alerts, 600, active=False)
    assert alerts == [] and restarts == [], "no active session: no watcher needed"
    run(state, alerts, 0, ok=True, fresh=False, up=100)
    assert alerts == [], "just booted: engine not stale yet"
    run(state, alerts, 0, ok=True, fresh=False); run(state, alerts, 60, ok=True, fresh=False)
    assert [a["title"] for a in alerts] == ["kidpc-test: screen-time engine stopped"] and alerts[0]["priority"] == 4, alerts
print("guard: PASS")
