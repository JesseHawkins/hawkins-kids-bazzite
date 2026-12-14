"""Offline test of admin/kidpc-webgames-dns.py (no AdGuard calls). Run: python3 -I ansible/tests/test_webgames_dns.py"""
import importlib.util
import pathlib
from datetime import datetime

import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("wg", REPO / "admin" / "kidpc-webgames-dns.py")
wg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wg)


def raises(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    return False


# List file: sections, comments dropped, lower case, order kept, no duplicates.
lists = wg.parse_list("# note\n[block]\npoki.com\n# x\nMiniplay.com  # inline\npoki.com\n[always]\nstake.com\n"
                      "[block-services]\ntiktok\n[always-services]\nkik\n[ask]\nabcya.com\n")
assert lists == {"block": ["poki.com", "miniplay.com"], "always": ["stake.com"], "block-services": ["tiktok"],
                 "always-services": ["kik"], "youtube-restricted": [], "ask": ["abcya.com"]}, lists
assert raises(wg.parse_list, "[blok]\npoki.com\n")          # typo in a section name
assert raises(wg.parse_list, "poki.com\n[block]\n")         # entry before any section
real = wg.parse_list((REPO / "admin/webgames-blocklist.txt").read_text())
assert "miniplay.com" in real["block"] and "stake.com" in real["always"] and "tiktok" in real["block-services"]
assert "abcya.com" in real["ask"] and "youtube.com" not in sum(real.values(), [])
for s, items in real.items():
    if s == "youtube-restricted":
        assert items == ["moderate"], items                      # Jesse, Dec 14 (#86)
    elif s.endswith("services"):
        assert all("." not in i for i in items), (s, items)    # ids, not domains
    else:
        assert all("." in i and " " not in i for i in items), (s, items)
seen = [d for s in ("block", "always", "ask") for d in real[s]]
assert len(seen) == len(set(seen)), "a domain is in two sections"

# Service expansion and scoping.
svc = [{"id": "tiktok", "rules": ["||tiktok.com^", "||tiktokv.com^", "||tiktok.com^"]},
       {"id": "x", "rules": ["||amazonaws.com^$dnstype=~CNAME", "|exact.example^", "||m.icloud.com^$dnsrewrite=NXDOMAIN;;", "@@||ok.com^"]}]
rules, missing = wg.service_rules(svc, ["tiktok", "nope", "x"])
assert rules[:2] == ["||tiktok.com^", "||tiktokv.com^"] and missing == ["nope"] and len(rules) == 6
ips = ["10.42.67.21", "10.42.67.22"]
assert wg.scoped("||tiktok.com^", ips) == "||tiktok.com^$client=10.42.67.21|10.42.67.22"
assert wg.scoped("||amazonaws.com^$dnstype=~CNAME", ips) == "||amazonaws.com^$dnstype=~CNAME,client=10.42.67.21|10.42.67.22"
assert wg.scoped("|exact.example^", ips[:1]) == "|exact.example^$client=10.42.67.21"
for skip in ("||m.icloud.com^$dnsrewrite=NXDOMAIN;;", "@@||ok.com^", "! note", "", "# x"):
    assert wg.scoped(skip, ips) is None, skip

# Inventory.
pcs = wg.kid_pcs((REPO / "ansible/inventory.ini").read_text())
assert pcs == [("kidpc-leo", "leo"), ("kidpc-ruby", "ruby"), ("kidpc-juno", "juno")], pcs

# Windows from the real group_vars. Monday in school: 16:15-19:30. Wednesday: 13:45-19:30.
gv = yaml.safe_load((REPO / "ansible/group_vars/kidpcs.yml").read_text())
mon = datetime(2026, 12, 14, 12, 0)
assert wg.game_window("leo", mon, gv, "") == (975, 1170)
assert wg.game_window("leo", datetime(2026, 12, 16, 12, 0), gv, "") == (825, 1170)
assert wg.game_window("leo", mon, gv, "out of school: 2026-12-14\n") == (570, 1170)  # out_of_school: 09:30-19:30
W = (975, 1170)
for hhmm, out in (("16:14", True), ("16:15", False), ("19:29", False), ("19:30", True), ("00:00", True)):
    h, m = map(int, hhmm.split(":"))
    assert wg.outside_window(W, mon.replace(hour=h, minute=m)) is out, hhmm
assert wg.outside_window(None, mon) is True  # no games that day: blocked all day

# Section content.
kids = [("leo", "10.42.67.21"), ("ruby", "10.42.67.22"), ("juno", "10.42.67.20")]
always = ["||stake.com^", "||poki.com^"]
window = ["||poki.com^", "||miniplay.com^", "@@||skip.me^"]
sec = wg.build_section(always, window, kids, kids[:2])
assert sec[0] == wg.BEGIN and sec[-1] == wg.END
assert "||stake.com^$client=10.42.67.21|10.42.67.22|10.42.67.20" in sec
assert "||miniplay.com^$client=10.42.67.21|10.42.67.22" in sec
assert not [r for r in sec if r.startswith("||poki.com^$client=10.42.67.21|10.42.67.22$")]
assert sum(1 for r in sec if r.startswith("||poki.com^")) == 1           # in always, not repeated
assert not [r for r in sec if "skip.me" in r]
assert "leo 10.42.67.21, ruby 10.42.67.22" in sec[6] and "2 always, 1 outside" in sec[6], sec[6]
inside = wg.build_section(always, window, kids, [])
assert [r for r in inside if r.startswith("||")] == [r for r in sec if r.startswith("||stake") or r.startswith("||poki")]
assert "nobody" in inside[6] and "0 outside" in inside[6]

# YouTube Restricted Mode rewrites (#86): all kids, all hours, first in the section.
yt = wg.youtube_rules(["moderate"])
assert len(yt) == 5 and yt[0] == "|www.youtube.com^$dnsrewrite=NOERROR;CNAME;restrictmoderate.youtube.com", yt
assert wg.youtube_rules(["strict"])[1] == "|m.youtube.com^$dnsrewrite=NOERROR;CNAME;restrict.youtube.com"
assert wg.youtube_rules([]) == []
assert raises(wg.youtube_rules, ["Moderate", "strict"]) and raises(wg.youtube_rules, ["on"])
rw = wg.build_section(always, window, kids, [], yt)
assert rw[7] == yt[0] + ",client=10.42.67.21|10.42.67.22|10.42.67.20", rw[7]
assert "5 rewrites" in rw[6] and [r for r in rw if r.startswith("||")] == [r for r in inside if r.startswith("||")]
assert wg.scoped(yt[0], ["10.42.67.21"]) is None                # rewrites never pass through scoped()

# Replace: append once, then replace in place; other rules untouched.
base = ["! Jesse's rules", "||a.com^", "@@||b.com^$client=10.42.67.21", ""]
r1 = wg.replace_section(base, sec)
assert r1[:3] == base[:3] and r1[3] == "!" and r1[4:] == sec
r2 = wg.replace_section(r1, inside)
assert r2[:4] == r1[:4] and r2[4:] == inside and wg.current_section(r2) == inside
r3 = wg.replace_section(r2 + ["||c.com^"], sec)  # rules added after the section stay after it
assert r3[-1] == "||c.com^" and wg.current_section(r3) == sec
for broken in ([wg.BEGIN], [wg.END], [wg.END, wg.BEGIN], [wg.BEGIN, wg.BEGIN, wg.END]):
    assert raises(wg.replace_section, base + broken, sec), broken
assert wg.current_section(base) is None

print("webgames dns: PASS")
