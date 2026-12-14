"""Offline test of admin/kidpc-webgames-dns.py (no AdGuard calls). Run: python3 -I ansible/tests/test_webgames_dns.py"""
import importlib.util
import pathlib
from datetime import datetime

import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("wg", REPO / "admin" / "kidpc-webgames-dns.py")
wg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wg)

# Block list: only [block], comments dropped, order kept, no duplicates.
doms = wg.block_domains("# note\n[block]\npoki.com\n# x\nMiniplay.com  # inline\npoki.com\n[ask]\nabcya.com\n")
assert doms == ["poki.com", "miniplay.com"], doms
real = wg.block_domains((REPO / "admin/webgames-blocklist.txt").read_text())
assert "miniplay.com" in real and "abcya.com" not in real and len(real) > 50

# Inventory.
pcs = wg.kid_pcs((REPO / "ansible/inventory.ini").read_text())
assert pcs == [("kidpc-leo", "leo"), ("kidpc-ruby", "ruby"), ("kidpc-juno", "juno")], pcs

# Windows from the real group_vars. Monday in school: 16:15-19:30. Wednesday: 13:45-19:30.
gv = yaml.safe_load((REPO / "ansible/group_vars/kidpcs.yml").read_text())
none = ""
mon = datetime(2026, 12, 14, 12, 0)
assert wg.game_window("leo", mon, gv, none) == (975, 1170)
assert wg.game_window("leo", datetime(2026, 12, 16, 12, 0), gv, none) == (825, 1170)
holiday = "out of school: 2026-12-14\n"
assert wg.game_window("leo", mon, gv, holiday) == (570, 1170)  # out_of_school: 09:30-19:30
W = (975, 1170)
for hhmm, out in (("16:14", True), ("16:15", False), ("19:29", False), ("19:30", True), ("00:00", True)):
    h, m = map(int, hhmm.split(":"))
    assert wg.outside_window(W, mon.replace(hour=h, minute=m)) is out, hhmm
assert wg.outside_window(None, mon) is True  # no games that day: blocked all day

# Section content.
sec = wg.build_section(["poki.com", "miniplay.com"], [("leo", "10.42.67.21"), ("ruby", "10.42.67.22")])
assert sec[0] == wg.BEGIN and sec[-1] == wg.END
assert "||miniplay.com^$client=10.42.67.21|10.42.67.22" in sec
empty = wg.build_section(["poki.com"], [])
assert not [r for r in empty if r.startswith("||")] and "nobody" in empty[6]

# Replace: append once, then replace in place; other rules untouched.
base = ["! Jesse's rules", "||a.com^", "@@||b.com^$client=10.42.67.21", ""]
r1 = wg.replace_section(base, sec)
assert r1[:3] == base[:3] and r1[3] == "!" and r1[4:] == sec
r2 = wg.replace_section(r1, empty)
assert r2[:4] == r1[:4] and r2[4:] == empty and wg.current_section(r2) == empty
r3 = wg.replace_section(r2 + ["||c.com^"], sec)  # rules added after the section stay after it
assert r3[-1] == "||c.com^" and wg.current_section(r3) == sec
for broken in ([wg.BEGIN], [wg.END], [wg.END, wg.BEGIN], [wg.BEGIN, wg.BEGIN, wg.END]):
    try:
        wg.replace_section(base + broken, sec)
        raise SystemExit("FAIL: broken markers accepted: %r" % broken)
    except ValueError:
        pass
assert wg.current_section(base) is None

print("webgames dns: PASS")
