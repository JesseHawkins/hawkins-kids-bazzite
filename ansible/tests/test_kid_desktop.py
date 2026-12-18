#!/usr/bin/env python3
"""Tests for files/hawkins-kid-desktop.py (#155): the no-session paths (file and database), and the wallpaper."""
import importlib.machinery
import importlib.util
import os
import pathlib
import sqlite3
import tempfile

HERE = pathlib.Path(__file__).resolve().parent.parent
loader = importlib.machinery.SourceFileLoader("kd", str(HERE / "files/hawkins-kid-desktop.py"))
spec = importlib.util.spec_from_loader("kd", loader)
kd = importlib.util.module_from_spec(spec)
loader.exec_module(kd)

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)
        print("FAIL: " + msg)


KONSOLE, BAZAAR, PORTAL = ("applications:org.kde.konsole.desktop", "applications:io.github.kolunmi.Bazaar.desktop",
                           "applications:io.github.ublue_os.yafti_gtk.desktop")
DROP = [KONSOLE, BAZAAR, PORTAL]
RC = """[Containments][1]
activityId=x
plugin=org.kde.plasma.folder

[Containments][1][Wallpaper][org.kde.image][General]
Image=file:///usr/share/wallpapers/Cluster/
SlidePaths=/usr/share/wallpapers/

[Containments][2][Applets][5]
plugin=org.kde.plasma.icontasks

[Containments][2][Applets][5][Configuration][General]
launchers=preferred://browser,applications:steam.desktop,%s,%s,%s,preferred://filemanager,applications:hawkins-my-screen-time.desktop
""" % (KONSOLE, BAZAAR, PORTAL)

with tempfile.TemporaryDirectory() as home:
    kd.RC = os.path.join(home, "appletsrc")
    kd.DB = os.path.join(home, "database")
    kd.running = lambda name: False
    open(kd.RC, "w").write(RC)
    c = sqlite3.connect(kd.DB)
    c.execute("CREATE TABLE ResourceLink (usedActivity TEXT, initiatingAgent TEXT, targettedResource TEXT, "
              "PRIMARY KEY(usedActivity, initiatingAgent, targettedResource))")
    favs = ["preferred://browser", "applications:steam.desktop", "applications:systemsettings.desktop", BAZAAR, PORTAL,
            KONSOLE, "applications:org.kde.dolphin.desktop"]
    c.executemany("insert into ResourceLink values (?, ?, ?)", [(":global", kd.FAV, f) for f in favs])
    c.execute("insert into ResourceLink values (':global', 'other.agent', ?)", (KONSOLE,))
    c.commit()
    c.close()

    check(kd.unpin(DROP) == "changed", "unpin changes")
    check(kd.launchers() == ["preferred://browser", "applications:steam.desktop", "preferred://filemanager",
                             "applications:hawkins-my-screen-time.desktop"], "pins left in order: %r" % kd.launchers())
    check(kd.unpin(DROP) == "same", "unpin twice: same")
    check("plugin=org.kde.plasma.icontasks" in open(kd.RC).read(), "rest of the file kept")

    check(kd.unfavorite(DROP) == "changed", "unfavorite changes")
    check([r for _, r in kd.favorites()] == ["preferred://browser", "applications:steam.desktop",
                                             "applications:systemsettings.desktop",
                                             "applications:org.kde.dolphin.desktop"], "favorites left: %r" % kd.favorites())
    check(kd.unfavorite(DROP) == "same", "unfavorite twice: same")
    c = sqlite3.connect(kd.DB)
    check(c.execute("select count(*) from ResourceLink where initiatingAgent='other.agent'").fetchone()[0] == 1,
          "other agents' links kept")
    c.close()

    check(kd.wallpaper() == "file:///usr/share/wallpapers/Cluster/", "wallpaper: %r" % kd.wallpaper())

    store = {}

    def fake_kconf(args):
        key = tuple(args[1:-1]) if args[0] == "kwriteconfig6" else tuple(args[1:])
        if args[0] == "kwriteconfig6":
            store[key] = args[-1]
            return ""
        return store.get(key, "")

    kd.kconf = fake_kconf
    check(kd.lockscreen() == "changed", "lock screen set")
    img = [v for k, v in store.items() if k[-1] == "Image"]
    check(img == ["file:///usr/share/wallpapers/Cluster/"], "lock screen image: %r" % store)
    check([v for k, v in store.items() if k[-1] == "WallpaperPlugin"] == ["org.kde.image"], "plugin")
    check(kd.lockscreen() == "same", "lock screen twice: same")

    os.remove(kd.RC)
    check(kd.wallpaper() == "" and kd.lockscreen() == "same", "no appletsrc: nothing to do")

print("kid desktop tests: " + ("FAIL" if FAILS else "PASS"))
raise SystemExit(1 if FAILS else 0)
