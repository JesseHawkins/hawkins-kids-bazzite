#!/usr/bin/python3
"""Dummy display plug: off while a real monitor is connected, on when it is the only display (#175).

The plug (HDMI, EDID identifier in /etc/hawkins/dummy-display.json) gives KWin a display when the real
monitor is off or unplugged, so remote desktop (KRdp, #29) and screenshots work. With both connected,
KWin's default is an extended desktop: the mouse, windows, games and messages can go to the plug, which
nobody sees. KWin keeps one layout per set of connected displays in each user's
~/.config/kwinoutputconfig.json (the login screen has its own). For every real monitor this PC has seen,
this script writes the layout "monitor + plug": the monitor on at 0,0 as the main display (priority 1),
the plug off. That is what KWin itself writes for `kscreen-doctor output.<plug>.disable` (checked on
Ruby, Dec 18). The layout "plug alone" stays KWin's default (on).

Runs as root at boot before the login screen (hawkins-dummy-display.service), when no KWin runs, so no
running KWin overwrites the change. Changes nothing when the file already has the layout.
Usage: hawkins-dummy-display [--root DIR] [--dry-run]
"""
import copy
import glob
import json
import os
import sys
import uuid

CONF = "/etc/hawkins/dummy-display.json"


def sections(doc):
    """(outputs list, setups list) of a kwinoutputconfig document; adds missing sections."""
    by = {s.get("name"): s for s in doc}
    for name in ("outputs", "setups"):
        if name not in by:
            by[name] = {"name": name, "data": []}
            doc.append(by[name])
    return by["outputs"]["data"], by["setups"]["data"]


def width(out):
    try:
        return int(out["mode"]["cvt"]["hdisplay"])
    except (KeyError, TypeError, ValueError):
        return 1920


def fix(doc, dummy_ids, template, monitors):
    """Return True when doc changed. monitors: real-monitor output entries seen on this PC."""
    outs, setups = sections(doc)
    changed = False
    dummy = next((i for i, o in enumerate(outs) if o.get("edidIdentifier") in dummy_ids), None)
    if dummy is None:
        if template is None:
            return False                      # no plug seen on this PC yet: nothing to do
        entry = copy.deepcopy(template)
        entry["uuid"] = str(uuid.uuid4())
        outs.append(entry)
        dummy = len(outs) - 1
        changed = True
    known = {(o.get("edidIdentifier"), o.get("edidHash")) for o in outs}
    for m in monitors:                        # monitors seen by another user of this PC
        if (m.get("edidIdentifier"), m.get("edidHash")) not in known:
            entry = copy.deepcopy(m)
            entry["uuid"] = str(uuid.uuid4())
            outs.append(entry)
            known.add((m.get("edidIdentifier"), m.get("edidHash")))
            changed = True
    for i, o in enumerate(outs):
        if i == dummy or o.get("edidIdentifier") in dummy_ids:
            continue
        want = {"lidClosed": False, "outputs": [
            {"enabled": True, "outputIndex": i, "position": {"x": 0, "y": 0}, "priority": 1, "replicationSource": ""},
            {"enabled": False, "outputIndex": dummy, "position": {"x": width(o), "y": 0}, "priority": 2,
             "replicationSource": ""}]}
        pair = [s for s in setups if not s.get("lidClosed")
                and sorted(x.get("outputIndex") for x in s.get("outputs", [])) == sorted([i, dummy])]
        if pair == [want]:
            continue
        for s in pair:
            setups.remove(s)
        setups.append(want)
        changed = True
    return changed


def main(argv):
    root = argv[argv.index("--root") + 1] if "--root" in argv else ""
    dry = "--dry-run" in argv
    try:
        conf = json.load(open(root + CONF))
    except (OSError, ValueError) as err:
        print("no config (%s): nothing to do" % err)
        return 0
    ids = set(conf.get("edid_ids", []))
    files = sorted(glob.glob(root + "/var/home/*/.config/kwinoutputconfig.json")
                   + glob.glob(root + "/var/lib/plasmalogin/.config/kwinoutputconfig.json"))
    docs, template, monitors, seen, new = {}, None, [], set(), set()
    for user in conf.get("users", []):     # a user who never logged in gets the file, so KWin's first
        f = root + "/var/home/%s/.config/kwinoutputconfig.json" % user     # layout is not "extended"
        if f not in files and os.path.isdir(os.path.dirname(f)):
            files.append(f)
            new.add(f)
    for f in files:
        try:
            docs[f] = [] if f in new else json.load(open(f))
        except (OSError, ValueError) as err:
            print("%s: skipped (%s)" % (f, err))
            continue
        for o in sections(docs[f])[0]:
            if o.get("edidIdentifier") in ids:
                template = template or o
            elif (o.get("edidIdentifier"), o.get("edidHash")) not in seen:
                seen.add((o.get("edidIdentifier"), o.get("edidHash")))
                monitors.append(o)
    template = template or conf.get("template")       # a PC whose users never saw the plug yet
    for f, doc in docs.items():
        if not fix(doc, ids, template, monitors):
            print("%s: ok" % f)
            continue
        print("%s: %s" % (f, "would change" if dry else "changed"))
        if dry:
            continue
        st = os.stat(os.path.dirname(f) if f in new else f)
        tmp = f + ".hawkins-tmp"
        with open(tmp, "w") as fh:
            json.dump(doc, fh, indent=4)
            fh.write("\n")
        os.chown(tmp, st.st_uid, st.st_gid)
        os.chmod(tmp, 0o600 if f in new else st.st_mode & 0o7777)
        os.replace(tmp, f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
