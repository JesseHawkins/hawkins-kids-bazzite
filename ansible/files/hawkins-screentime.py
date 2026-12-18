#!/usr/bin/env python3
"""Game windows to the minute for Timekpr-nExT PlayTime (issue #8).

Timekpr cannot start or stop games at 16:15: it works in whole hours. This runs every minute
(systemd timer) and only adjusts today's remaining PlayTime with `timekpra --setplaytimeleft`:

  outside the window  -> remaining game time 0 (a running game is killed by Timekpr)
  first minute inside -> grant the full allowance, once per day
  game running inside -> cap remaining time to the minutes left in the window, so Timekpr's
                         15/10/5/2/1 minute warnings fire before the window closes

State is read from the clock and Timekpr each run, so a PC that boots mid-window catches up.
Config: /etc/hawkins/screentime.json (written by ansible/timekpr.yml):
  {"users": {"leo": {"1": "1615-1930", "2": null, ...}}}   weekday 1 = Monday, null = no games
Users the credit engine enforces (all users when its mode is "enforce", else enforce_users in
/etc/hawkins/credits.json) are skipped: the engine sets their game time, and two writers would fight.
"""
import datetime
import json
import os
import re
import subprocess
import sys

CONF = os.environ.get("HAWKINS_SCREENTIME_CONF", "/etc/hawkins/screentime.json")
STATE_DIR = os.environ.get("HAWKINS_SCREENTIME_STATE", "/var/lib/hawkins-screentime")
TIMEKPRA = os.environ.get("TIMEKPRA", "/usr/bin/timekpra")
CREDITS_CONF = os.environ.get("HAWKINS_CREDITS_CONF", "/etc/hawkins/credits.json")
SLACK = 90  # seconds: do not touch the allowance for smaller differences


def parse_window(text):
    """'1615-1930' -> (975, 1170) minutes after midnight. None or '' -> None."""
    if not text:
        return None
    m = re.fullmatch(r"(\d{2})(\d{2})-(\d{2})(\d{2})", str(text).strip())
    if not m:
        raise ValueError("bad game window %r, want HHMM-HHMM" % text)
    a = int(m.group(1)) * 60 + int(m.group(2))
    b = int(m.group(3)) * 60 + int(m.group(4))
    if not 0 <= a < b <= 24 * 60:
        raise ValueError("bad game window %r" % text)
    return a, b


def decide(now_min, window, left, running, opened):
    """Return (new_left_seconds or None for no change, opened_today).

    now_min: minutes after midnight. window: (start, end) minutes or None.
    left: PlayTime seconds left today. running: a game process is active.
    opened: the window was already opened today.
    """
    if window is None or not window[0] <= now_min < window[1]:
        return (0 if left > 0 else None), opened and window is not None and now_min >= window[1]
    start, end = window
    seconds_to_end = (end - now_min) * 60
    if not opened:
        grant = min((end - start) * 60, seconds_to_end)
        return (grant if left != grant else None), True
    if running and left > seconds_to_end + SLACK:
        return seconds_to_end, True
    return None, True


def userinfo(user):
    out = subprocess.run([TIMEKPRA, "--userinfo", user], capture_output=True, text=True, check=True).stdout
    vals = dict(re.findall(r"^([A-Z_]+):\s*(-?\d+)\s*$", out, re.M))
    return int(vals["PLAYTIME_LEFT_DAY"]), int(vals.get("ACTUAL_ACTIVE_PLAYTIME_ACTIVITY_COUNT", "0")) > 0


def load_state(user, today):
    try:
        with open(os.path.join(STATE_DIR, user + ".json")) as f:
            s = json.load(f)
        return bool(s.get("opened")) if s.get("date") == today else False
    except (OSError, ValueError):
        return False


def save_state(user, today, opened):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(os.path.join(STATE_DIR, user + ".json"), "w") as f:
        json.dump({"date": today, "opened": opened}, f)


def run(now=None):
    now = now or datetime.datetime.now()
    conf = json.load(open(CONF))
    today = now.date().isoformat()
    now_min = now.hour * 60 + now.minute
    status = 0
    try:
        credits = json.load(open(CREDITS_CONF))
        # enforce mode: the engine sets every user's game time (go-live, #99); otherwise only its test users
        skip = set(conf["users"]) if credits.get("mode") == "enforce" else set(credits.get("enforce_users", []))
    except (OSError, ValueError):
        skip = set()
    for user, days in conf["users"].items():
        if user in skip:
            continue
        try:
            window = parse_window(days.get(str(now.isoweekday())))
            left, running = userinfo(user)
            new_left, opened = decide(now_min, window, left, running, load_state(user, today))
            if new_left is not None:
                subprocess.run([TIMEKPRA, "--setplaytimeleft", user, "=", str(new_left)], check=True,
                               capture_output=True)
                print("%s %s: game time left %d -> %d (window %s)" % (now.strftime("%F %T"), user, left, new_left, window))
            save_state(user, today, opened)
        except (subprocess.CalledProcessError, ValueError, KeyError) as err:
            print("%s: %s" % (user, err), file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(run())
