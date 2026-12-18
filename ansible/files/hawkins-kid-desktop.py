#!/usr/bin/env python3
"""Kid desktop tidy-up (#155). Run as the kid. Each command prints "changed" or "same" on its last line.

  hawkins-kid-desktop unpin ITEM...        remove taskbar pins (e.g. applications:org.kde.konsole.desktop)
  hawkins-kid-desktop unfavorite ITEM...   remove start menu Favorites
  hawkins-kid-desktop wallpaper            print the desktop wallpaper (file:// URL), or nothing
  hawkins-kid-desktop lockscreen           lock screen uses the desktop wallpaper

Plasma keeps taskbar pins in ~/.config/plasma-org.kde.plasma.desktop-appletsrc (launchers=a,b,c) and start menu
Favorites in the activity manager's database (ResourceLink rows, agent org.kde.plasma.favorites.applications).
- Session running: change them through Plasma's own APIs (D-Bus evaluateScript; the activity manager's
  UnlinkResourceFromActivity), so the running session does not write the old state back.
- No session: edit the file and the database; Plasma reads them at the next login.
"""
import os
import re
import sqlite3
import subprocess
import sys

TASKS = ("org.kde.plasma.icontasks", "org.kde.plasma.taskmanager")
RC = os.path.expanduser("~/.config/plasma-org.kde.plasma.desktop-appletsrc")
DB = os.path.expanduser("~/.local/share/kactivitymanagerd/resources/database")
FAV = "org.kde.plasma.favorites.applications"

JS = """
var out = "same";
var drop = %(drop)s;
panels().forEach(function (p) {
  p.widgets().forEach(function (w) {
    if (%(types)s.indexOf(w.type) < 0) return;
    w.currentConfigGroup = ["General"];
    var l = w.readConfig("launchers", []);
    if (typeof l === "string") l = l ? l.split(",") : [];
    var k = l.filter(function (x) { return drop.indexOf(x) < 0; });
    if (k.length !== l.length) { w.writeConfig("launchers", k); w.reloadConfig(); out = "changed"; }
  });
});
print(out);
"""


def running(name):
    return subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", name], capture_output=True).returncode == 0


def js_list(items):
    return "[" + ",".join('"%s"' % i for i in items) + "]"


def launchers():
    try:
        with open(RC) as f:
            return [x for line in f if line.startswith("launchers=") for x in line.strip()[10:].split(",") if x]
    except OSError:
        return []


def unpin(items):
    if not set(items) & set(launchers()):
        return "same"
    if running("plasmashell"):
        js = JS % {"drop": js_list(items), "types": js_list(TASKS)}
        subprocess.run(["busctl", "--user", "call", "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell",
                        "evaluateScript", "s", js], check=True, capture_output=True, timeout=30)
        return "changed" if not set(items) & set(launchers()) else "failed"
    with open(RC) as f:
        lines = f.readlines()
    out = []
    for line in lines:
        if line.startswith("launchers="):
            line = "launchers=%s\n" % ",".join(x for x in line.strip()[10:].split(",") if x and x not in items)
        out.append(line)
    tmp = RC + ".hawkins-tmp"
    with open(tmp, "w") as f:
        f.writelines(out)
    os.replace(tmp, RC)
    return "changed"


def favorites():
    if not os.path.exists(DB):
        return []
    c = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    try:
        return c.execute("select usedActivity, targettedResource from ResourceLink where initiatingAgent = ?",
                         (FAV,)).fetchall()
    finally:
        c.close()


def unfavorite(items):
    rows = [(a, r) for a, r in favorites() if r in items]
    if not rows:
        return "same"
    if running("kactivitymanagerd"):
        for a, r in rows:
            subprocess.run(["busctl", "--user", "call", "org.kde.ActivityManager", "/ActivityManager/Resources/Linking",
                            "org.kde.ActivityManager.ResourcesLinking", "UnlinkResourceFromActivity", "sss", FAV, r, a],
                           check=True, capture_output=True, timeout=30)
    else:
        c = sqlite3.connect(DB)
        with c:
            c.executemany("delete from ResourceLink where usedActivity = ? and initiatingAgent = ? and "
                          "targettedResource = ?", [(a, FAV, r) for a, r in rows])
        c.close()
    return "changed" if not [r for _, r in favorites() if r in items] else "failed"


def wallpaper():
    """The Image of the first desktop containment's org.kde.image wallpaper."""
    try:
        with open(RC) as f:
            text = f.read()
    except OSError:
        return ""
    m = re.search(r"^\[Containments\]\[\d+\]\[Wallpaper\]\[org\.kde\.image\]\[General\]\n(?:(?!\[).*\n)*?Image=(.+)$",
                  text, re.M)
    return m.group(1).strip() if m else ""


def kconf(args):
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip()


def lockscreen():
    img = wallpaper()
    if not img:
        return "same"
    path = ["--file", "kscreenlockerrc", "--group", "Greeter", "--group", "Wallpaper", "--group", "org.kde.image",
            "--group", "General"]
    want = {("--group", "Greeter", "--key", "WallpaperPlugin"): "org.kde.image",
            tuple(path[2:]) + ("--key", "Image"): img, tuple(path[2:]) + ("--key", "PreviewImage"): img}
    changed = False
    for keys, value in want.items():
        if kconf(["kreadconfig6", "--file", "kscreenlockerrc"] + list(keys)) != value:
            kconf(["kwriteconfig6", "--file", "kscreenlockerrc"] + list(keys) + [value])
            changed = True
    return "changed" if changed else "same"


def main(argv):
    if not argv or argv[0] not in ("unpin", "unfavorite", "wallpaper", "lockscreen"):
        print(__doc__, file=sys.stderr)
        return 2
    cmd, items = argv[0], argv[1:]
    if cmd == "wallpaper":
        print(wallpaper())
        return 0
    res = {"unpin": unpin, "unfavorite": unfavorite}[cmd](items) if cmd in ("unpin", "unfavorite") else lockscreen()
    print(res)
    return 1 if res == "failed" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
