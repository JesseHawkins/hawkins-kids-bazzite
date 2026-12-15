#!/usr/bin/env python3
"""Tests for admin/kidpc-usage-snapshot.py (#89). No network: pure functions only."""
import datetime as dt
import importlib.util
import json
import pathlib

REPO = pathlib.Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("snap", REPO / "admin/kidpc-usage-snapshot.py")
snap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snap)

# Steam: a game with two processes, one session; a second game never removed (still open);
# a removal for a process the log never added is ignored.
lines = [
    ["2026-12-14T16:15:11-08:00", "adding", "674940", "1"],
    ["2026-12-14T16:15:12-08:00", "adding", "674940", "2"],
    ["2026-12-14T16:30:00-08:00", "removing", "674940", "9"],
    ["2026-12-14T16:42:10-08:00", "removing", "674940", "1"],
    ["2026-12-14T16:42:11-08:00", "removing", "674940", "2"],
    ["2026-12-14T17:00:00-08:00", "adding", "674940", "3"],
    ["2026-12-14T17:10:00-08:00", "removing", "674940", "3"],
    ["2026-12-14T18:00:00-08:00", "adding", "1", "5"],
]
s = snap.steam_sessions(lines)
assert [(g, a.strftime("%H:%M"), b.strftime("%H:%M"), o) for g, a, b, o in s] == [
    ("674940", "16:15", "16:42", False), ("674940", "17:00", "17:10", False), ("1", "18:00", "18:00", True)], s
assert round(snap.merged_minutes([(a, b) for _, a, b, _ in s])) == 37

# Overlapping spans count once.
t0 = dt.datetime(2026, 12, 14, 10, 0)
assert snap.merged_minutes([(t0, t0 + dt.timedelta(minutes=30)), (t0 + dt.timedelta(minutes=10), t0 + dt.timedelta(minutes=40))]) == 40

# Query log lines: block rule = blocked; Safe Search and $dnsrewrite = not blocked; junk = None.
blocked = json.dumps({"T": "2026-12-14T11:07:34.123456789-08:00", "QH": "melonsandbox.com.", "QT": "A", "IP": "10.42.67.21",
                      "Result": {"Reason": 3, "IsFiltered": True}})
safe = json.dumps({"T": "2026-12-14T11:07:35-08:00", "QH": "www.google.com", "QT": "A", "IP": "10.42.67.21",
                   "Result": {"Reason": 7, "IsFiltered": True}})
plain = json.dumps({"T": "2026-12-14T11:07:36.5-08:00", "QH": "WWW.YouTube.com", "QT": "HTTPS", "IP": "10.42.67.21", "Result": {}})
r = snap.parse_querylog_line(blocked)
assert r[0].isoformat() == "2026-12-14T11:07:34-08:00" and r[1:] == ("10.42.67.21", "melonsandbox.com", "A", True), r
assert snap.parse_querylog_line(safe)[4] is False
assert snap.parse_querylog_line(plain)[2:] == ("www.youtube.com", "HTTPS", False)
assert snap.parse_querylog_line("not json") is None

# Splitting by day: rows land on their own day; days outside the range are dropped.
remote = {"firefox": {"visits": [["2026-12-13T23:59:00-08:00", "u", "t"]], "views": [["2026-12-14T08:00:00-08:00", "x", "u", "t", 60000]]},
          "kde": [["2026-12-14T16:28:41-08:00", "org.kde.systemsettings", "kcm:kcm_pulseaudio"]], "steam": [], "prism": [],
          "kills": [["2026-12-12 11:23:10", 3]], "steam_names": {}, "host": "kidpc-leo"}
rec = snap.split_by_day(remote, [("2026-12-14T09:00:00-08:00", "a.com", False, "origin")], ["2026-12-13", "2026-12-14"])
assert len(rec["2026-12-13"]["firefox"]["visits"]) == 1 and not rec["2026-12-14"]["firefox"]["visits"]
assert len(rec["2026-12-14"]["firefox"]["views"]) == 1 and len(rec["2026-12-14"]["dns"]) == 1
assert rec["2026-12-14"]["kde"] and not rec["2026-12-13"]["kills"] and not rec["2026-12-14"]["kills"]

# Play counters: only increases count; a new instance counts from 0.
assert snap.counter_delta({"26.3": 106506, "new": 60, "same": 5}, {"26.3": 100506, "same": 5}) == {"26.3": 6000, "new": 60}

# Admin test windows: lookups inside are dropped.
w = snap.load_test_windows("# note\nleo 2026-12-14T07:45 2026-12-14T09:35 tests\nbad line\n")
kept, dropped = snap.drop_tests([["2026-12-14T08:00:00-08:00", "stake.com", True, "origin"],
                                 ["2026-12-14T11:07:34-08:00", "melonsandbox.com", True, "origin"]], w["leo"])
assert dropped == 1 and kept[0][1] == "melonsandbox.com", (kept, dropped)
assert not w["ruby"]

# Summary: web minutes, YouTube apart, inside/outside the window, listed blocks only, settings pages.
day = {"dns": [["2026-12-14T11:07:34-08:00", "melonsandbox.com", True, "origin"],
               ["2026-12-14T11:07:35-08:00", "doubleclick.net", True, "origin"]],
       "firefox": {"visits": [], "views": [
           ["2026-12-14T15:00:00-08:00", "x", "https://www.youtube.com/watch?v=1", "Video - YouTube", 30 * 60000],
           ["2026-12-14T17:00:00-08:00", "x", "https://totaljerkface.com/happy_wheels.tjf", "Happy Wheels", 10 * 60000]]},
       "kde": [["2026-12-14T16:28:41-08:00", "org.kde.systemsettings", "kcm:kcm_pulseaudio"],
               ["2026-12-14T16:28:37-08:00", "org.kde.plasma.kicker", "applications:systemsettings.desktop"]],
       "steam": [], "prism": [["2026-12-14T17:11:53-08:00", "26.3"]], "kills": [], "steam_names": {},
       "totals": {"timekpr_time_spent_day": "3600", "timekpr_last_checked": "2026-12-14 23:50:00", "prism_seconds": {"26.3": 1200}}}
prev = {"totals": {"prism_seconds": {"26.3": 600}}}
out = snap.summarize("2026-12-14", day, prev, (16 * 60 + 15, 19 * 60 + 30), lambda n: n, lambda n: n == "melonsandbox.com")
assert out["web_min"] == 40 and out["youtube_min"] == 30 and out["web_in_window"] == 10 and out["web_outside"] == 30, out
assert out["blocked"] == [("melonsandbox.com", 1)] and out["other_blocked"] == 1
assert out["settings"] == ["kcm_pulseaudio"] and out["apps"] == [("systemsettings", 1)]
assert out["pc_min"] == 60 and out["minecraft_min"] == 10 and out["minecraft_launches"] == 1
assert snap.summarize("2026-12-14", day, None, None, lambda n: n, lambda n: False)["minecraft_min"] is None

print("usage snapshot tests: PASS")
