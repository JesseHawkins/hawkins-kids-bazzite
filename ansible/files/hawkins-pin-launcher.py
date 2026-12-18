#!/usr/bin/env python3
"""Pin a launcher to the user's Plasma taskbar (#137). Run as that user. Prints "added" or "present".

Usage: hawkins-pin-launcher applications:hawkins-my-screen-time.desktop

Plasma keeps the pinned launchers in ~/.config/plasma-org.kde.plasma.desktop-appletsrc
(launchers=a,b,c in the [Configuration][General] group of each task manager applet).
- Plasma running: change it through Plasma's own scripting API (D-Bus evaluateScript), so Plasma does not
  write the old list back over the file.
- Plasma not running: edit the file; Plasma reads it at the next login.
Only appends; never removes or reorders existing pins.
"""
import os
import re
import subprocess
import sys

TASKS = ("org.kde.plasma.icontasks", "org.kde.plasma.taskmanager")
RC = os.path.expanduser("~/.config/plasma-org.kde.plasma.desktop-appletsrc")

JS = """
var out = "present";
panels().forEach(function (p) {
  p.widgets().forEach(function (w) {
    if (%(types)s.indexOf(w.type) < 0) return;
    w.currentConfigGroup = ["General"];
    var l = w.readConfig("launchers", []);
    if (typeof l === "string") l = l ? l.split(",") : [];
    if (l.indexOf(%(item)s) < 0) { l.push(%(item)s); w.writeConfig("launchers", l); w.reloadConfig(); out = "added"; }
  });
});
print(out);
"""


def plasma_running():
    r = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "plasmashell"], capture_output=True)
    return r.returncode == 0


def via_dbus(item):
    js = JS % {"types": repr(list(TASKS)).replace("'", '"'), "item": '"%s"' % item}
    subprocess.run(["busctl", "--user", "call", "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell",
                    "evaluateScript", "s", js], check=True, capture_output=True, timeout=30)
    # evaluateScript returns nothing useful: read back what Plasma saved.
    return item in "".join(launcher_lines())


def launcher_lines():
    try:
        with open(RC) as f:
            return [line for line in f if line.startswith("launchers=")]
    except OSError:
        return []


def via_file(item):
    with open(RC) as f:
        lines = f.readlines()
    applets, group = set(), None
    for line in lines:                                  # groups of task manager applets
        if line.startswith("["):
            group = line.strip()
        elif group and line.strip() in ("plugin=%s" % t for t in TASKS):
            applets.add(group)
    changed, out, group = False, [], None
    for line in lines:
        if line.startswith("["):
            group = line.strip()
        elif group and group.endswith("[Configuration][General]") and group[:-len("[Configuration][General]")] in applets:
            m = re.match(r"launchers=(.*)", line.rstrip("\n"))
            if m and item not in m.group(1).split(","):
                line = "launchers=%s\n" % ",".join([x for x in m.group(1).split(",") if x] + [item])
                changed = True
        out.append(line)
    if changed:
        tmp = RC + ".hawkins-tmp"
        with open(tmp, "w") as f:
            f.writelines(out)
        os.replace(tmp, RC)
    return changed


def main(argv):
    if len(argv) != 1 or not argv[0].startswith("applications:"):
        print(__doc__, file=sys.stderr)
        return 2
    item = argv[0]
    if item in "".join(launcher_lines()).replace("launchers=", ",").replace("\n", ",").split(","):
        print("present")
        return 0
    if plasma_running():
        ok = via_dbus(item)
    else:
        ok = os.path.exists(RC) and via_file(item)
    print("added" if ok else "not added (no task manager found)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
