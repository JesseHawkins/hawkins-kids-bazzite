#!/usr/bin/env python3
"""My Screen Time (#95): the kid's own meters, and "Ask for more FUN". Runs as the kid. Stdlib + kdialog.

Reads /var/lib/hawkins-credits/public/<user>.json (written by the credit engine every 30 s).
An ask is a file in /var/lib/hawkins-credits/asks (mode 1733: the kid can create, not list or read);
the engine checks who wrote it, keeps the 2-a-day limit and sends it to the parents' phones.

Usage: hawkins-mytime          (the desktop launcher runs this)
       hawkins-mytime --text   print the window text (test)
"""
import glob
import json
import os
import pwd
import re
import subprocess
import sys
import time

VAR = os.environ.get("HAWKINS_CREDITS_VAR", "/var/lib/hawkins-credits")
TITLE = "My Screen Time"


def hm(secs):
    h, m = divmod(max(0, int(secs)) // 60, 60)
    return "%d:%02d" % (h, m)


def clock(hhmm):
    """'16:15' -> '4:15 PM'."""
    h, m = (int(x) for x in hhmm.split(":"))
    return "%d:%02d %s" % (h % 12 or 12, m, "AM" if h < 12 else "PM")


def desktop_name(app_id):
    for d in ("/usr/share/applications", "/var/lib/flatpak/exports/share/applications",
              os.path.expanduser("~/.local/share/flatpak/exports/share/applications")):
        try:
            with open(os.path.join(d, app_id + ".desktop")) as f:
                for line in f:
                    if line.startswith("Name="):
                        return line[5:].strip()
        except OSError:
            continue
    return None


def steam_name(appid):
    for root in ("~/.local/share/Steam", "~/.steam/steam", "~/.var/app/com.valvesoftware.Steam/.local/share/Steam"):
        for path in glob.glob(os.path.expanduser(root + "/steamapps/appmanifest_%s.acf" % appid)):
            try:
                m = re.search(r'"name"\s+"([^"]+)"', open(path, errors="replace").read())
            except OSError:
                continue
            if m:
                return m.group(1)
    return "Steam game %s" % appid


def nice(key, names=None):
    """'steam:427520' -> 'Factorio', 'web:YouTube' -> 'YouTube', 'app:org.kde.krita' -> 'Krita'.

    Steam ids never show raw (#145): the engine's names map first, then the manifests, then 'Steam game N'.
    """
    if names and key in names:
        return names[key]
    kind, _, rest = key.partition(":")
    if kind == "steam":
        return steam_name(rest)
    if kind == "web":
        return rest
    if kind == "app":
        if rest in ("?", "plasmashell", "kwin_wayland", "org.kde.plasmashell"):
            return None                                   # the desktop itself, not an app
        if rest.startswith("steam_app_"):
            return steam_name(rest[len("steam_app_"):])
        return desktop_name(rest) or rest.rsplit(".", 1)[-1]
    return key.capitalize() if not rest else key


def text(p):
    lines = []
    day = {"school": "School day", "offday": "No school today", "free": "Free day"}.get(p["day"], p["day"])
    reason = p.get("reason") or ""
    for prefix in ("no school: ", "free day: ", "school day: "):
        if reason.startswith(prefix):
            reason = reason[len(prefix):]                 # "no school: snow day" -> "No school today (snow day)"
    lines.append("%s%s" % (day, (" (%s)" % reason) if reason and reason not in ("school day", "weekend", "free day") else ""))
    lines.append("")
    if p.get("free"):
        lines.append("FUN: no limit today")
    else:
        lines.append("FUN left: %s" % hm(p["fun_left"]))
        lines.append("   Today: %s, up to %s with your bank" % (hm(p["fun_base"]), hm(p["fun_max"])))
    if p.get("fun_window"):
        a, b = p["fun_window"].split("-")
        lines.append("   FUN hours: %s to %s" % (clock(a), clock(b)))
    else:
        lines.append("   No FUN hours today")
    lines.append("PC TIME left: %s of %s" % (hm(p["pc_left"]), hm(p["pc_cap"])))
    lines.append("Bank: %s" % hm(p.get("bank", 0)))
    sales = p.get("sales") or []
    if sales:
        lines.append("")
        lines.append("On sale this week:")
        for s in sales:
            lines.append("   %s (%s %s)" % (s.get("note") or "a sale", "half" if s.get("rate") == 0.5 else
                                            "%d%%" % round(100 * (s.get("rate") or 0)), "FUN" if s.get("meter") == "fun" else "PC TIME"))
    top = p.get("top", [])
    keys = {k for k, _ in top}
    top = [(k, v) for k, v in top if not (k.startswith("app:steam_app_") and "steam:" + k[len("app:steam_app_"):] in keys)]
    used = [(nice(k, p.get("names")), v) for k, v in top if v >= 60]
    used = [(n, v) for n, v in used if n]
    if used:
        lines.append("")
        lines.append("Today you used:")
        for n, v in used[:5]:
            lines.append("   %s  %s" % (hm(v), n))
    if p.get("mode") != "enforce":
        lines.append("")
        lines.append("(Counting only. Limits start when the family plan starts.)")
    return "\n".join(lines)


def kdialog(*args):
    return subprocess.run(["kdialog", "--title", TITLE] + list(args), capture_output=True, text=True)


def ask(user):
    r = kdialog("--inputbox", "What do you want more FUN for?\nMom or Dad will see this on their phone.", "")
    if r.returncode != 0:
        return
    path = os.path.join(VAR, "asks", "%s.%d" % (user, time.time()))
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(r.stdout.strip()[:200])
    except OSError:
        kdialog("--sorry", "The ask could not be sent. Tell Mom or Dad.")
        return
    kdialog("--passivepopup", "Sending to Mom and Dad...", "5")


def main(argv):
    user = pwd.getpwuid(os.getuid()).pw_name
    try:
        with open(os.path.join(VAR, "public", user + ".json")) as f:
            p = json.load(f)
    except (OSError, ValueError):
        msg = "Screen time is not counted for %s on this PC." % user
        print(msg) if "--text" in argv else kdialog("--msgbox", msg)
        return 0
    body = text(p)
    if "--text" in argv:
        print(body)
        return 0
    can_ask = p.get("mode") == "enforce" and not p.get("free") and p.get("asks_left", 0) > 0
    if not can_ask:
        kdialog("--msgbox", body + ("\n\nYou asked for more 2 times today." if p.get("mode") == "enforce"
                                    and not p.get("free") and p.get("asks_left", 0) <= 0 else ""))
        return 0
    r = kdialog("--yes-label", "Ask for more FUN", "--no-label", "Close", "--yesno",
                body + "\n\nYou can ask for more FUN %d more time%s today." % (p["asks_left"], "" if p["asks_left"] == 1 else "s"))
    if r.returncode == 0:
        ask(user)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
