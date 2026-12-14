#!/usr/bin/env python3
"""Tests for admin/kidpc-infractions.py (#86). No network: pure functions only."""
import datetime as dt
import importlib.util
import pathlib

REPO = pathlib.Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("inf", REPO / "admin/kidpc-infractions.py")
inf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inf)

text = """# header
[block]
# Portals (big ones)
# second line of the same note
poki.com
miniplay.com  # inline

# Feeds
kick.com
[block-services]
# Social
tiktok
[always]
# Gambling
stake.com
[always-services]
kik
[youtube-restricted]
moderate
[ask]
discord.com
"""
cats = inf.parse_categories(text)
assert cats == {"poki.com": ("block", "Portals"), "miniplay.com": ("block", "Portals"), "kick.com": ("block", "Feeds"),
                "tiktok": ("block-services", "Social"), "stake.com": ("always", "Gambling"),
                "kik": ("always-services", "always-services")}, cats
real = inf.parse_categories((REPO / "admin/webgames-blocklist.txt").read_text())
assert real["vpn.mozilla.org"] == ("always", "Firefox built-in VPN"), real["vpn.mozilla.org"]
assert real["melonsandbox.com"][0] == "block" and "discord.com" not in real

services = [{"id": "tiktok", "name": "TikTok", "rules": ["||tiktok.com^", "||tiktokcdn.com^", "|exact.tt^", "||x.com^$dnstype=A"]},
            {"id": "kik", "name": "Kik", "rules": ["||kik.com^"]}]
idx = inf.build_index(cats, services)
assert idx["tiktok.com"] == ("block", "Social", "TikTok") and idx["kik.com"] == ("always", "social and video apps", "Kik")
assert "exact.tt" not in idx and "x.com" not in idx

assert inf.match("www.poki.com", idx) == ("block", "Portals", "poki.com")
assert inf.match("poki.com.", idx) == ("block", "Portals", "poki.com")
assert inf.match("cdn.poki.com", idx) is None                 # embed or asset, not the site
assert inf.match("api.stake.com", idx) == ("always", "Gambling", "stake.com")   # always: any host
assert inf.match("m.tiktok.com", idx)[2] == "TikTok" and inf.match("v16.tiktokcdn.com", idx) is None
assert inf.match("example.org", idx) is None

now = dt.datetime(2026, 12, 14, 14, 0, tzinfo=dt.timezone.utc)
t = lambda m: now - dt.timedelta(minutes=m)
rows = [(t(5), "leo", "www.poki.com"), (t(4), "leo", "poki.com"), (t(3), "leo", "api.stake.com"),
        (t(3), "ruby", "cdn.poki.com"), (t(2), "juno", "www.tiktok.com")]
found, sent = inf.collect(rows, idx, {}, now)
assert [(s, n) for _, s, _, _, n in found["leo"]] == [("poki.com", 2), ("stake.com", 1)], found
assert "ruby" not in found and found["juno"][0][1] == "TikTok"
assert set(sent) == {"leo|poki.com", "leo|stake.com", "juno|TikTok"}
again, sent2 = inf.collect(rows, idx, sent, now + dt.timedelta(minutes=30))
assert again == {}                                              # within the hour: quiet
later, _ = inf.collect(rows, idx, sent, now + dt.timedelta(minutes=61))
assert set(later) == {"leo", "juno"}
_, old = inf.collect([], idx, {"leo|poki.com": (now - dt.timedelta(days=2)).isoformat()}, now)
assert old == {}                                                # old entries are dropped

title, prio, body = inf.message("leo", found["leo"])
assert title == "leo: blocked 2 sites" and prio == 4, (title, prio)
assert body.splitlines()[0] == "13:55 poki.com (Portals): blocked outside game time, 2 lookups", body
assert "stake.com (Gambling): blocked all hours, 1 lookup" in body and "embeds" in body.splitlines()[-1]
assert inf.message("juno", found["juno"])[:2] == ("juno: blocked TikTok", 3)

print("infractions: PASS")
