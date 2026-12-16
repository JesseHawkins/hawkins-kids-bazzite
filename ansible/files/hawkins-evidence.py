#!/usr/bin/env python3
"""Screenshot of a kid's screen when a rule is broken (#113). Root only. Stdlib + Spectacle.

Jesse, Dec 15: evidence only when a rule is broken, and the Family Screen Plan says so, so a dispute is
about what to do next, not about what happened. Never on a timer.

Callers: hawkins-guard (Firefox policy changed, VPN or account signals) and homelab kidpc-infractions
(gambling, proxy and VPN sites, over ssh). Usage: hawkins-evidence USER|@seat REASON...
  @seat: the tracked user (kid or guest, /etc/hawkins/credits.json) whose screen is on now. Never the admin.

- Only an active, unlocked graphical session is captured (a locked screen shows nothing of use).
- At most one picture per user per 2 minutes and 30 a day.
- Saved to /var/lib/hawkins-evidence/<date>/<time>-<user>.png plus a .txt with the reason; root 0600,
  folder 0700. Kept 7 days.
Prints the saved path, or "skipped: WHY". Exit 0 either way (a caller must never fail on this).
"""
import datetime as dt
import glob
import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
import time

VAR = os.environ.get("HAWKINS_EVIDENCE_VAR", "/var/lib/hawkins-evidence")
CREDITS_CONF = os.environ.get("HAWKINS_CREDITS_CONF", "/etc/hawkins/credits.json")
KEEP_DAYS = 7
GAP = 120
PER_DAY = 30


def session_ok(user):
    """True when USER has an active, unlocked graphical session on the seat."""
    out = subprocess.run(["loginctl", "list-sessions", "--no-legend"], capture_output=True, text=True, timeout=10).stdout
    for line in out.splitlines():
        f = line.split()
        if len(f) >= 3 and f[2] == user:
            p = subprocess.run(["loginctl", "show-session", f[0], "-p", "Type", "-p", "Active", "-p", "LockedHint",
                                "-p", "Class"], capture_output=True, text=True, timeout=10).stdout
            v = dict(x.split("=", 1) for x in p.split() if "=" in x)
            if v.get("Class") == "user" and v.get("Type") in ("wayland", "x11") and v.get("Active") == "yes" \
                    and v.get("LockedHint") == "no":
                return True
    return False


def capture(user, uid, dest):
    """Spectacle in the user's session writes into the user's runtime dir; root then moves it."""
    run = "/run/user/%d" % uid
    socks = sorted(glob.glob(run + "/wayland-[0-9]"))
    tmp = os.path.join(run, ".hawkins-evidence-%d.png" % os.getpid())
    env = ["XDG_RUNTIME_DIR=" + run, "DBUS_SESSION_BUS_ADDRESS=unix:path=%s/bus" % run, "QT_QPA_PLATFORM=wayland",
           "WAYLAND_DISPLAY=" + (os.path.basename(socks[0]) if socks else "wayland-0")]
    r = subprocess.run(["runuser", "-u", user, "--", "env"] + env + ["timeout", "20", "spectacle", "--background",
                        "--nonotify", "--fullscreen", "--output", tmp], capture_output=True, text=True, timeout=30)
    try:                                                  # the kid owns this file: open once, no symlinks, check the fd
        fd = os.open(tmp, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return "spectacle wrote nothing (exit %d): %s" % (r.returncode, (r.stderr or "").strip()[:120])
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != uid or not 0 < st.st_size < 64 << 20:
            return "unexpected file from spectacle"
        with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out, \
                os.fdopen(os.dup(fd), "rb") as src:
            shutil.copyfileobj(src, out)
    finally:
        os.close(fd)
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return None


def prune(now):
    cut = (now.date() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    for d in glob.glob(os.path.join(VAR, "20*")):
        if os.path.basename(d) < cut:
            shutil.rmtree(d, ignore_errors=True)


def main(argv, now=None, ok=session_ok, cap=capture):
    if len(argv) < 2:
        print("usage: hawkins-evidence USER REASON...")
        return 0
    user, reason = argv[0], " ".join(argv[1:])[:300]
    if user == "@seat":
        try:
            tracked = json.load(open(CREDITS_CONF)).get("users") or []
        except (OSError, ValueError):
            tracked = []
        user = next((u for u in tracked if ok(u)), None)
        if not user:
            print("skipped: no tracked user at the screen")
            return 0
    try:
        uid = pwd.getpwnam(user).pw_uid
    except KeyError:
        print("skipped: no user %s" % user)
        return 0
    now = now or dt.datetime.now()
    os.makedirs(VAR, mode=0o700, exist_ok=True)
    os.chmod(VAR, 0o700)
    prune(now)
    state_f = os.path.join(VAR, "state.json")
    try:
        state = json.load(open(state_f))
    except (OSError, ValueError):
        state = {}
    s = state.setdefault(user, {})
    if s.get("day") != now.date().isoformat():
        s.update(day=now.date().isoformat(), count=0)
    if now.timestamp() - s.get("last", 0) < GAP:
        print("skipped: one picture per %d s" % GAP)
        return 0
    if s["count"] >= PER_DAY:
        print("skipped: %d pictures today already" % PER_DAY)
        return 0
    if not ok(user):
        print("skipped: no unlocked session for %s" % user)
        return 0
    day = os.path.join(VAR, now.date().isoformat())
    os.makedirs(day, mode=0o700, exist_ok=True)
    base = os.path.join(day, "%s-%s" % (now.strftime("%H%M%S"), re.sub(r"[^a-z0-9_-]", "", user)))
    err = cap(user, uid, base + ".png")
    if err:
        print("skipped: " + err)
        return 0
    with open(os.open(base + ".txt", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write("%s %s: %s\n" % (now.isoformat(timespec="seconds"), user, reason))
    s.update(last=now.timestamp(), count=s["count"] + 1)
    tmp = state_f + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(state, f)
    os.replace(tmp, state_f)
    print(base + ".png")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as err:  # noqa: BLE001 (evidence must never break the caller)
        print("skipped: %s" % str(err)[:200])
        sys.exit(0)
