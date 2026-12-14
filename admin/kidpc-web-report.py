#!/usr/bin/env python3
"""Which sites did the kids visit? Two sources, ranked by use:
  1. AdGuard Home query log (DNS), for every device on the network.
  2. Firefox history on each kid PC (read over ssh), with real time on page.
DNS alone misses sites: each PC caches lookups (about 17 to 40 percent never reach AdGuard), and a
game on github.io or itch.io hides behind a shared domain. History has the page title and the time.

  python3 admin/kidpc-web-report.py                 last 24 hours, all kids
  python3 admin/kidpc-web-report.py --hours 72 --top 60
  python3 admin/kidpc-web-report.py --kid ruby

Read only. Nothing is changed on AdGuard or the PCs. Credentials come from the env file
/srv/homelab/config/secrets/adguard.env (override with ADGUARD_ENV). They are never printed.
History is copied to a private temp folder, read, and deleted. It needs `ssh jesse@kidpc-<kid>` with
passwordless sudo (build-sudo.yml, #30). A PC that is off is skipped with a warning. --no-history skips it.
History is blind to private windows and to history the kid cleared. Check the DNS section for those.

What the numbers mean:
  queries  DNS lookups. A page makes many, so this is a rough size, not a visit count.
  min      minutes in which the kid's PC looked the site up. Closer to "how long" than queries.
           Background polling inflates it (a site left open in a tab keeps counting).
  page     minutes Firefox says the page was in front of the kid (total view time). The best "how long".
  visits   page loads recorded in Firefox history.
  list     BLOCK = on admin/webgames-blocklist.txt [block] or [always]; ask = on its [ask] section; - = not listed.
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
import sqlite3
import subprocess
import ssl
import sys
import tempfile
import time
import tarfile
import io
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIST_FILE = ROOT / "admin/webgames-blocklist.txt"
ENV_FILE = os.environ.get("ADGUARD_ENV", "/srv/homelab/config/secrets/adguard.env")
KIDS = ("juno", "leo", "ruby")

# Two-part public suffixes we meet. Anything else is cut to the last two labels.
SUFFIX2 = {"co.uk", "org.uk", "ac.uk", "com.au", "net.au", "co.nz", "co.jp", "com.br", "co.in", "com.mx", "co.za"}

# Hosting domains where every game or page lives on its own subdomain: keep the subdomain.
HOSTING = {"github.io", "itch.io", "netlify.app", "pages.dev", "vercel.app", "web.app", "firebaseapp.com",
           "glitch.me", "repl.co", "replit.app", "weebly.com", "wixsite.com", "blogspot.com", "gitlab.io",
           "onrender.com", "herokuapp.com", "fly.dev", "surge.sh", "neocities.org", "scratch.mit.edu"}

# Words that make a page look like a game when its site is not on the lists.
GAMEY = re.compile(r"\b(games?|play (online|free|now)|unblocked|arcade|sandbox|simulator|clicker|tycoon|obby|"
                   r"minecraft|roblox|fnaf|geometry dash|io game|multiplayer|speedrun|mods?)\b|\.io\b", re.I)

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
    if ".".join(parts[-2:]) in HOSTING:
        return ".".join(parts[-3:])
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
        elif section in ("block", "always"):  # [*-services] hold AdGuard ids, not domains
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


LOG_REACHED = [None]  # oldest log entry read, to warn when the log ends before the window


def fetch(env, since, ips, which):
    """Yield (time, kid, name, blocked) for the kids' A/AAAA/HTTPS lookups since `since`.
    which = "ORIGIN" or "REPLICA": the PCs use both AdGuard servers, and each logs only what it answered."""
    base = env["ADGUARD_%s_URL" % which].rstrip("/")
    token = base64.b64encode(("%s:%s" % (env["ADGUARD_%s_USER" % which], env["ADGUARD_%s_PASS" % which])).encode()).decode()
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
        rows = []
        for attempt in range(4):  # AdGuard sometimes returns an empty page mid-log; asking again works
            with opener.open(base + "/control/querylog?" + urllib.parse.urlencode(q), timeout=60) as r:
                rows = json.load(r).get("data") or []
            if rows:
                break
            time.sleep(1.5)
        if not rows:
            return
        for e in rows:
            t = parse_time(e["time"])
            LOG_REACHED[0] = t
            if t < since:
                return
            kid = ips.get(e.get("client"))
            if kid and e["question"]["type"] in ("A", "AAAA", "HTTPS"):
                yield t, kid, e["question"]["name"].rstrip(".").lower(), str(e.get("reason", "")).startswith("Filtered")
        older = rows[-1]["time"]


def fetch_history(kid, since):
    """Firefox history for one kid PC: (visits, views). Returns None if the PC is unreachable."""
    cmd = ("sudo -n bash -c 'cd /var/home/%s/.var/app/org.mozilla.firefox/config/mozilla/firefox/*.default-release "
           "&& tar c places.sqlite places.sqlite-wal 2>/dev/null'" % kid)
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "jesse@kidpc-" + kid, cmd],
                       capture_output=True)
    if r.returncode != 0 or not r.stdout:
        return None
    visits, views = [], []
    with tempfile.TemporaryDirectory(prefix="kidweb.") as d:  # mode 0700, removed on exit
        tarfile.open(fileobj=io.BytesIO(r.stdout)).extractall(d, filter="data")
        db = sqlite3.connect("file:%s/places.sqlite?mode=ro" % d, uri=True)
        us = int(since.timestamp() * 1e6)
        for url, title, when in db.execute(
                "SELECT p.url, p.title, v.visit_date FROM moz_historyvisits v JOIN moz_places p ON p.id=v.place_id "
                "WHERE v.visit_date >= ?", (us,)):
            visits.append((url, title or "", dt.datetime.fromtimestamp(when / 1e6).astimezone()))
        try:
            for url, title, ms, created in db.execute(
                    "SELECT p.url, p.title, m.total_view_time, m.created_at FROM moz_places_metadata m "
                    "JOIN moz_places p ON p.id=m.place_id WHERE m.created_at >= ?", (us // 1000,)):
                views.append((url, title or "", ms or 0, dt.datetime.fromtimestamp(created / 1e3).astimezone()))
        except sqlite3.OperationalError:
            pass  # old Firefox: no view-time table
        db.close()
    return visits, views


def host_of(url):
    m = re.match(r"https?://([^/:?#]+)", url)
    return m.group(1).lower() if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--top", type=int, default=40, help="rows in the main table")
    ap.add_argument("--kid", choices=KIDS)
    ap.add_argument("--all", action="store_true", help="include background system domains")
    ap.add_argument("--no-history", action="store_true", help="DNS only; do not read Firefox history")
    a = ap.parse_args()

    env = load_env(ENV_FILE)
    ips = kid_ips()
    block, ask = load_lists()
    now = dt.datetime.now().astimezone()
    since = now - dt.timedelta(hours=a.hours)
    kids = [k for k in KIDS if not a.kid or k == a.kid]

    q = collections.defaultdict(collections.Counter)                       # site -> kid -> DNS queries
    mins = collections.defaultdict(lambda: collections.defaultdict(set))   # site -> kid -> DNS minute buckets
    hosts = collections.defaultdict(collections.Counter)                   # site -> full host -> queries
    dns_blocked = collections.Counter()                                    # site -> queries AdGuard already blocked
    seen = collections.defaultdict(lambda: [None, None])                   # site -> first, last (either source)
    total = collections.Counter()
    pages = collections.defaultdict(collections.Counter)                   # site -> kid -> page loads (history)
    view = collections.defaultdict(collections.Counter)                    # site -> kid -> seconds on page
    titles = collections.defaultdict(collections.Counter)                  # site -> title -> loads
    hist_total = {}

    def touch(site, t):
        lo, hi = seen[site]
        seen[site] = [min(lo, t) if lo else t, max(hi, t) if hi else t]

    # AdGuard sometimes ends the log early (an empty page mid-log, different each run). Read again,
    # up to 4 times, and keep the run that reached back the furthest. Both servers are read and
    # merged: the PCs use either one, and each logs only the lookups it answered.
    rows_dns, dns_gaps = [], []
    for which in ("ORIGIN", "REPLICA"):
        if "ADGUARD_%s_URL" % which not in env:
            continue
        best = None
        for attempt in range(4):
            LOG_REACHED[0] = None
            got = list(fetch(env, since, ips, which))
            if best is None or len(got) > len(best[0]):
                best = (got, LOG_REACHED[0])
            if LOG_REACHED[0] and LOG_REACHED[0] <= since:
                break
        rows_dns += best[0]
        if best[1] and best[1] > since + dt.timedelta(minutes=30):
            dns_gaps.append("AdGuard %s log only reaches back to %s" % (which.lower(), best[1].strftime("%a %H:%M")))
    for t, kid, name, was_blocked in rows_dns:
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
        touch(site, t)

    warn = [g + "; DNS numbers before that are missing" for g in dns_gaps]
    if not a.no_history:
        for kid in kids:
            h = fetch_history(kid, since)
            if h is None:
                warn.append("%s: history not read (PC off or ssh failed)" % kid)
                continue
            visits, views = h
            hist_total[kid] = len(visits)
            for url, title, when in visits:
                host = host_of(url)
                if host and (a.all or not is_system(host)):
                    site = registrable(host)
                    pages[site][kid] += 1
                    titles[site][title or host] += 1
                    touch(site, when)
            for url, title, ms, when in views:
                host = host_of(url)
                if host and (a.all or not is_system(host)):
                    view[registrable(host)][kid] += ms / 1000.0

    sites = set(q) | set(pages)
    print("KID WEB REPORT  %s to %s  (%.0f hours)" % (
        since.strftime("%a %b %d %H:%M"), now.strftime("%a %b %d %H:%M"), a.hours))
    for w in warn:
        print("WARNING " + w)
    if not sites:
        print("Nothing found. Are the PCs on? Is AdGuard the PC's DNS server?")
        return 0
    print("\nPER KID")
    print("  %-6s %9s %7s %11s %9s %12s" % ("kid", "queries", "sites", "page loads", "page min", "game-listed"))
    for k in kids:
        ks = [s for s in sites if q[s][k] or pages[s][k]]
        gl = [s for s in ks if list_status(s, block, ask) == "BLOCK"]
        print("  %-6s %9d %7d %11s %9.0f %12d" % (
            k, total[k], len(ks), hist_total.get(k, "n/a"), sum(view[s][k] for s in sites) / 60, len(gl)))

    def vmin(s):
        return max([view[s][k] for k in kids] or [0]) / 60.0

    def dmin(s):
        return max([len(mins[s][k]) for k in kids] or [0])

    def row(site, extra=True):
        dns = "  ".join("%s %d/%dm" % (k[:1], q[site][k], len(mins[site][k])) for k in kids if q[site][k]) or "-"
        pg = "  ".join("%s %dp/%.0fm" % (k[:1], pages[site][k], view[site][k] / 60) for k in kids if pages[site][k]) or "-"
        lo, hi = seen[site]
        line = "  %-28s %-5s %-22s %-22s %s-%s%s" % (
            site[:28], list_status(site, block, ask), dns, pg,
            lo.astimezone().strftime("%H:%M"), hi.astimezone().strftime("%H:%M"),
            "  (DNS blocked %d)" % dns_blocked[site] if dns_blocked[site] else "")
        if extra:
            top = titles[site].most_common(1)
            if top:
                line += "\n      page: " + top[0][0][:90]
            else:
                hs = ", ".join(h for h, _ in hosts[site].most_common(2))
                if hs != site:
                    line += "\n      hosts: " + hs
        return line

    hdr = "  %-28s %-5s %-22s %-22s %s" % ("site", "list", "DNS queries/min", "page loads/min", "seen")
    ranked = sorted(sites, key=lambda s: (-vmin(s), -dmin(s), -sum(q[s].values())))
    print("Kid letters: %s. Ranked by time on page, then DNS minutes. Times are for the busiest kid." % (
        ", ".join("%s=%s" % (k[:1], k) for k in kids)))

    for label, want in (("GAME SITES ON THE BLOCK LIST: who used them and when", "BLOCK"),
                        ("ASK LIST: learning sites that are also games (you decide)", "ask")):
        hit = [s for s in ranked if list_status(s, block, ask) == want]
        print("\n%s: %d" % (label, len(hit)))
        if hit:
            print(hdr)
            for s in hit:
                print(row(s))

    unlisted = [s for s in ranked if list_status(s, block, ask) == "-"]
    gamey = [s for s in unlisted if any(GAMEY.search(t) for t in titles[s]) or GAMEY.search(s)]
    print("\nLOOKS LIKE A GAME, NOT LISTED: %d  (judged by page title or name; add real games to admin/webgames-blocklist.txt)" % len(gamey))
    if gamey:
        print(hdr)
        for s in gamey[:a.top]:
            print(row(s))
    rest = [s for s in unlisted if s not in gamey]
    print("\nTOP %d OTHER SITES NOT ON ANY LIST" % min(a.top, len(rest)))
    print(hdr)
    for s in rest[:a.top]:
        print(row(s))
    if len(rest) > a.top:
        print("\n%d more not shown. Use --top 200 to see them." % (len(rest) - a.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
