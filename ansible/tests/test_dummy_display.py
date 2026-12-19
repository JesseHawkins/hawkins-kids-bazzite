"""Offline test of ansible/files/hawkins-dummy-display.py (#175). Run: python3 -I ansible/tests/test_dummy_display.py"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "ansible/files/hawkins-dummy-display.py"
PLUG = "TST 1 0 1 2020 0"


def out(conn, ident, w=1920, h=1080):
    return {"connectorName": conn, "edidIdentifier": ident, "edidHash": ident.replace(" ", ""), "uuid": "u-" + conn,
            "mode": {"cvt": {"hdisplay": w, "vdisplay": h}, "flags": 1}, "scale": 1}


def solo(i):
    return {"lidClosed": False, "outputs": [{"enabled": True, "outputIndex": i, "position": {"x": 0, "y": 0},
                                             "priority": 1, "replicationSource": ""}]}


tmp = pathlib.Path(tempfile.mkdtemp())
(tmp / "etc/hawkins").mkdir(parents=True)
(tmp / "etc/hawkins/dummy-display.json").write_text(json.dumps({"edid_ids": [PLUG], "users": ["kid", "guest"]}))
kid = tmp / "var/home/kid/.config/kwinoutputconfig.json"
dad = tmp / "var/home/dad/.config/kwinoutputconfig.json"
greeter = tmp / "var/lib/plasmalogin/.config/kwinoutputconfig.json"
(tmp / "var/home/guest/.config").mkdir(parents=True)
for f in (kid, dad, greeter):
    f.parent.mkdir(parents=True, exist_ok=True)
# Kid: monitor A and the plug, extended (KWin's default after the plug went in).
kid.write_text(json.dumps([{"name": "outputs", "data": [out("DP-1", "MON 1 0 1 2019 0", 1920, 1200), out("HDMI-A-2", PLUG)]},
                           {"name": "setups", "data": [solo(0), {"lidClosed": False, "outputs": [
                               {"enabled": True, "outputIndex": 0, "position": {"x": 0, "y": 0}, "priority": 1, "replicationSource": ""},
                               {"enabled": True, "outputIndex": 1, "position": {"x": 1920, "y": 0}, "priority": 2, "replicationSource": ""}]}]}]))
# Dad: monitor B only, never saw the plug. Login screen: monitor A only.
dad.write_text(json.dumps([{"name": "outputs", "data": [out("DP-2", "MON 2 0 1 2021 0")]}, {"name": "setups", "data": [solo(0)]}]))
greeter.write_text(json.dumps([{"name": "outputs", "data": [out("DP-1", "MON 1 0 1 2019 0", 1920, 1200)]}, {"name": "setups", "data": [solo(0)]}]))


def run(*extra):
    r = subprocess.run([sys.executable, "-I", str(SCRIPT), "--root", str(tmp), *extra], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def pairs(f):
    d = json.loads(f.read_text())
    outs, setups = d[0]["data"], d[1]["data"]
    plug = next(i for i, o in enumerate(outs) if o["edidIdentifier"] == PLUG)
    res = {}
    for s in setups:
        idx = {x["outputIndex"]: x for x in s["outputs"]}
        if plug in idx and len(idx) == 2:
            mon = next(i for i in idx if i != plug)
            res[outs[mon]["edidIdentifier"]] = (idx[mon], idx[plug])
    return res


before = kid.read_text()
assert "would change" in run("--dry-run") and kid.read_text() == before, "dry run writes nothing"
print(run())
for f in (kid, dad, greeter, tmp / "var/home/guest/.config/kwinoutputconfig.json"):
    p = pairs(f)
    assert set(p) == {"MON 1 0 1 2019 0", "MON 2 0 1 2021 0"}, (f, p)       # every monitor this PC has seen
    for mon, plug in p.values():
        assert mon["enabled"] and mon["priority"] == 1 and mon["position"] == {"x": 0, "y": 0}, (f, mon)
        assert plug["enabled"] is False, (f, plug)
assert pairs(kid)["MON 1 0 1 2019 0"][1]["position"]["x"] == 1920
d = json.loads(kid.read_text())
assert len([s for s in d[1]["data"] if len(s["outputs"]) == 2 and s["outputs"][0]["outputIndex"] == 0]) == 1, "old extended layout replaced"
assert d[1]["data"][0] == solo(0), "other layouts untouched"
assert oct(os.stat(tmp / "var/home/guest/.config/kwinoutputconfig.json").st_mode & 0o777) == "0o600"
assert "changed" not in run(), "second run changes nothing"
print("dummy display: PASS")
