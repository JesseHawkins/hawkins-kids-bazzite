#!/usr/bin/env python3
"""Which sites did the kids visit? Reads the AdGuard Home query log (DNS) and ranks sites by use.

  python3 admin/kidpc-web-report.py                 last 24 hours, all kids
  python3 admin/kidpc-web-report.py --hours 72 --top 60
  python3 admin/kidpc-web-report.py --kid ruby

Read only. Nothing is changed on AdGuard or the PCs. Credentials come from the env file
/srv/homelab/config/secrets/adguard.env (override with ADGUARD_ENV). They are never printed.

What the numbers mean:
  queries  DNS lookups. A page makes many, so this is a rough size, not a visit count.
  min      minutes in which the kid's PC looked the site up. Closer to "how long" than queries.
           Background polling inflates it (a site left open in a tab keeps counting).
  list     BLOCK = on admin/webgames-blocklist.txt [block]; ask = on its [ask] section; - = not listed.
AdGuard keeps 7 days of log at most, so --hours above 168 returns nothing extra.
"""
import argparse
import base64
import collections
import datetime as dt
import json
import os
import pathlib
import re
import socket
import ssl
import sys
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIST_FILE = ROOT / "admin/webgames-blocklist.txt"
ENV_FILE = os.environ.get("ADGUARD_ENV", "/srv/homelab/config/secrets/adguard.env")
KIDS = ("juno", "leo", "ruby")

# Two-part public suffixes we meet. Anything else is cut to the last two labels.
SUFFIX2 = {"co.uk", "org.uk", "ac.uk", "com.au", "net.au", "co.nz", "co.jp", "com.br", "co.in", "com.mx", "co.za"}

# Background traffic nobody chose to visit. Hidden unless --all.
SYSTEM = (
    "mozilla.org", "mozilla.com", "mozilla.net", "firefox.com", "mozaws.net", "fedoraproject.org",
    "flathub.org", "ostree.fedoraproject.org", "digicert.com", "letsencrypt.org", "lencr.org",
    "sectigo.com", "globalsign.com", "ntp.org", "pool.ntp.org", "msftconnecttest.com",
    "gvt1.com", "gvt2.com", "kde.org", "freedesktop.org", "snapcraft.io", "localdomain", "local",
    "in-addr.arpa", "ip6.arpa", "1password.com", "1passwordservices.com", "1passwordusercontent.com",
    "timekpr.local", "rpmfusion.org", "ghcr.io", "github.com", "githubusercontent.com",
    # CDNs and page plumbing: every site uses them, so they say nothing about what a kid did.
    "fastly.net", "fastly-edge.com", "akamaiedge.net", "akamai.net", "akamaihd.net", "cloudflare.net",
    "cloudfront.net", "edgekey.net", "edgesuite.net", "azureedge.net", "gstatic.com", "googleapis.com",
    "googleusercontent.com", "mozgcp.net", "go-vip.net", "doubleclick.net", "googlesyndication.com",
    "google-analytics.com", "googletagmanager.com", "gvt1.com", "amazonaws.com",
    # The Steam client talks to these all day and night, even with no game running.
    "steamserver.net", "steamstatic.com", "steamcontent.com", "steamusercontent.com", "valvesoftware.com",
)


def parse_time(text):
    """AdGuard times: 2026-12-05T18:28:39.24242-08:00 (1 to 9 fraction digits)."""
    m = re.match(r"(.*?T\d\d:\d\d:\d\d)(?:\.(\d+))?(.*)$", text)
    return dt.datetime.fromisoformat("%s.%s%s" % (m.group(1), (m.group(2) or "0").ljust(6, "0")[:6], m.group(3)))


def load_env(path):
    env = {}
    for line in pathlib.Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip("'\"")
    return env


def registrable(name):
    name = name.rstrip(".").lower()
    parts = name.split(".")
    if len(parts) <= 2:
        return name
    if ".".join(parts[-2:]) in SUFFIX2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def load_lists():
    block, ask, section = set(), set(), None
    for line in LIST_FILE.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("["):
            section = line.strip("[]")
        elif section == "block":
            block.add(line.lower())
        elif section == "ask":
            ask.add(line.lower())
    return block, ask


def list_status(name, block, ask):
    """BLOCK/ask/- for a full host name. A listed domain covers its subdomains."""
    labels = name.lower().rstrip(".").split(".")
    for i in range(len(labels) - 1):
        cand = ".".join(labels[i:])
        if cand in block:
            return "BLOCK"
        if cand in ask:
            return "ask"
    return "-"


def is_system(name):
    return any(name == s or name.endswith("." + s) for s in SYSTEM)


def kid_ips():
    ips = {}
    for k in KIDS:
        try:
            ips[socket.gethostbyname("kidpc-" + k)] = k
        except OSError:
            pass
    return ips


def fetch(env, since, ips):
    """Yield (time, kid, name, blocked) for the kids' A/AAAA/HTTPS lookups since `since`."""
    base = env["ADGUARD_ORIGIN_URL"].rstrip("/")
    token = base64.b64encode(("%s:%s" % (env["ADGUARD_ORIGIN_USER"], env["ADGUARD_ORIGIN_PASS"])).encode()).decode()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False  # homelab LAN, self-signed certificate
    ctx.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
    opener.addheaders = [("Authorization", "Basic " + token)]  # AdGuard sends no auth challenge
    older = ""
    while True:
        q = {"limit": 500}
        if older:
            q["older_than"] = older
        with opener.open(base + "/control/querylog?" + urllib.parse.urlencode(q), timeout=60) as r:
            page = json.load(r)
        rows = page.get("data") or []
        if not rows:
            return
        for e in rows:
            t = parse_time(e["time"])
            if t < since:
                return
            kid = ips.get(e.get("client"))
            if kid and e["question"]["type"] in ("A", "AAAA", "HTTPS"):
                yield t, kid, e["question"]["name"].rstrip(".").lower(), str(e.get("reason", "")).startswith("Filtered")
        older = rows[-1]["time"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--top", type=int, default=40, help="rows in the main table")
    ap.add_argument("--kid", choices=KIDS)
    ap.add_argument("--all", action="store_true", help="include background system domains")
    a = ap.parse_args()

    env = load_env(ENV_FILE)
    ips = kid_ips()
    block, ask = load_lists()
    now = dt.datetime.now().astimezone()
    since = now - dt.timedelta(hours=a.hours)

    q = collections.defaultdict(lambda: collections.Counter())     # site -> kid -> queries
    mins = collections.defaultdict(lambda: collections.defaultdict(set))  # site -> kid -> minute buckets
    hosts = collections.defaultdict(collections.Counter)           # site -> full host -> queries
    dns_blocked = collections.Counter()                            # site -> queries AdGuard already blocked
    seen = collections.defaultdict(lambda: [None, None])           # site -> first, last
    total = collections.Counter()
    for t, kid, name, was_blocked in fetch(env, since, ips):
        if a.kid and kid != a.kid:
            continue
        if not a.all and is_system(name):
            continue
        site = registrable(name)
        q[site][kid] += 1
        mins[site][kid].add(int(t.timestamp() // 60))
        hosts[site][name] += 1
        total[kid] += 1
        dns_blocked[site] += was_blocked
        lo, hi = seen[site]
        seen[site] = [min(lo, t) if lo else t, max(hi, t) if hi else t]

    kids = [k for k in KIDS if not a.kid or k == a.kid]
    print("KID WEB REPORT  %s to %s  (%.0f hours, DNS log)" % (
        since.strftime("%a %b %d %H:%M"), now.strftime("%a %b %d %H:%M"), a.hours))
    if not total:
        print("No lookups found. Is the PC on? Is AdGuard the PC's DNS server?")
        return 0
    print("\nPER KID")
    print("  %-6s %9s %7s %12s" % ("kid", "queries", "sites", "game-listed"))
    for k in kids:
        sites = [s for s in q if q[s][k]]
        gl = [s for s in sites if list_status(s, block, ask) == "BLOCK"]
        print("  %-6s %9d %7d %12d" % (k, total[k], len(sites), len(gl)))

    def row(site, extra=True):
        per = "  ".join("%s %d/%dm" % (k[:1], q[site][k], len(mins[site][k])) for k in kids if q[site][k])
        lo, hi = seen[site]
        st = list_status(site, block, ask)
        line = "  %-30s %-5s %6d %5d  %-28s %s-%s%s" % (
            site[:30], st, sum(q[site].values()), max(len(mins[site][k]) for k in kids), per,
            lo.astimezone().strftime("%H:%M"), hi.astimezone().strftime("%H:%M"),
            "  (DNS blocked %d)" % dns_blocked[site] if dns_blocked[site] else "")
        top = ", ".join(h for h, _ in hosts[site].most_common(2))
        if extra and top != site:
            line += "\n      hosts: " + top
        return line

    hdr = "  %-30s %-5s %6s %5s  %-28s %s" % ("site", "list", "query", "min", "kid queries/minutes", "seen")
    ranked = sorted(q, key=lambda s: (-max(len(mins[s][k]) for k in kids), -sum(q[s].values())))
    print("Kid letters: %s. Ranked by minutes seen, then queries." % ", ".join("%s=%s" % (k[:1], k) for k in kids))

    for label, want in (("GAME SITES ON THE BLOCK LIST: who used them and when", "BLOCK"),
                        ("ASK LIST: learning sites that are also games (you decide)", "ask")):
        hit = [s for s in ranked if list_status(s, block, ask) == want]
        print("\n%s: %d" % (label, len(hit)))
        if hit:
            print(hdr)
            for s in hit:
                print(row(s, extra=False))

    unlisted = [s for s in ranked if list_status(s, block, ask) == "-"]
    print("\nTOP %d SITES NOT ON ANY LIST (review: add games to admin/webgames-blocklist.txt)" % a.top)
    print(hdr)
    for s in unlisted[:a.top]:
        print(row(s))
    print("\n%d more unlisted sites not shown. Use --top 200 to see them." % max(0, len(unlisted) - a.top)
          if len(unlisted) > a.top else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
