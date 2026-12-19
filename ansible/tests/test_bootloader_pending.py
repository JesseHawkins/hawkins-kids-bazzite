"""Offline test of files/system/usr/libexec/hawkins/bootloader-update-pending (#133).
Exit 1 (skip the unit) only when bootupd reports every component at the latest version.
Run: python3 -I ansible/tests/test_bootloader_pending.py"""
import json
import os
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "files/system/usr/libexec/hawkins/bootloader-update-pending"


def run(status, rc=0):
    """Run the check with a fake bootupctl that prints status (dict or raw text) and exits rc."""
    d = pathlib.Path(tempfile.mkdtemp())
    body = status if isinstance(status, str) else json.dumps(status)
    (d / "out").write_text(body)
    fake = d / "bootupctl"
    fake.write_text("#!/bin/sh\ncat %s\nexit %d\n" % (d / "out", rc))
    fake.chmod(0o755)
    env = dict(os.environ, PATH="%s:/usr/bin:/bin" % d)
    return subprocess.run(["python3", "-I", str(SCRIPT)], env=env, capture_output=True, text=True).returncode


def comps(*states):
    return {"components": {"C%d" % i: {"updatable": s} for i, s in enumerate(states)}}


cases = [
    ("all current: skip", comps("at-latest-version"), 0, 1),
    ("two current: skip", comps("at-latest-version", "at-latest-version"), 0, 1),
    ("update pending: run", comps("upgradable"), 0, 0),
    ("one of two pending: run", comps("at-latest-version", "upgradable"), 0, 0),
    ("would downgrade: run", comps("would-downgrade"), 0, 0),
    ("no update available: run", comps("no-update-available"), 0, 0),
    ("no components: run", {"components": {}}, 0, 0),
    ("bootupctl fails: run", comps("at-latest-version"), 1, 0),
    ("bad JSON: run", "not json", 0, 0),
    ("no components key: run", {"adoptable": {}}, 0, 0),
]
bad = [name for name, status, rc, want in cases if run(status, rc) != want]
assert not bad, "failed: %s" % ", ".join(bad)
print("bootloader pending: PASS (%d cases)" % len(cases))
