#!/usr/bin/env python3
"""Save each kid's PC use every day, and report it over days or weeks (#89).

Goal: back a change to the kids' access with data. AdGuard keeps 7 days of log, the PCs keep
journal and history for a while; this keeps one file per kid per day on homelab:

    local/usage/<kid>/<YYYY-MM-DD>.json.gz     (local/ is gitignored; folder mode 0700)

What a day file holds (raw facts, no judgement):
  dns       every A/AAAA/HTTPS lookup by the kid's PC on both AdGuard servers: time, name, blocked
  firefox   page visits (time, url, title) and time on page (Firefox's moz_places_metadata)
  kde       app launches and System Settings pages opened (KDE activity database, kcm:...)
  steam     game process start and stop lines from the journal, with game names
  prism     Minecraft launches from the journal
  kills     Timekpr game kills (killing N PT processes)
  totals    counters read at collection time: Timekpr PC and game time today, Steam play minutes
            per game, Prism play seconds per instance, Lutris hours per game. Daily play time for
            a game = this day's counter minus the day before (needs two nightly runs).

Usage (from homelab; needs ssh jesse@kidpc-<kid> with sudo -n, and ssh dns and ssh nas to read the AdGuard
  query log files, read only):
  kidpc-usage-snapshot.py collect               today and yesterday (the nightly timer runs this)
  kidpc-usage-snapshot.py collect --days 8      backfill: AdGuard has at most 7 days
  kidpc-usage-snapshot.py report [--days 14] [--kid leo]

A PC that is off is skipped with a warning; its day files keep the data they had.
History is blind to private windows and cleared history; DNS is not (each PC caches some lookups).
"""
import argparse
import datetime as dt
import gzip
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.parse
from collections import Counter, defaultdict

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(os.environ.get("KIDPC_USAGE_DIR", ROOT / "local/usage"))
KIDS = ("juno", "leo", "ruby")
# Admin tests run from a kid PC look like the kid. One line each: kid start end note (ISO, local time).
TEST_WINDOWS = OUT / "test-windows.txt"
# AdGuard query log files, read over ssh (origin Pi, replica container on the NAS).
LOG_FILES = {
    "origin": ("dns", ["/opt/AdGuardHome/data/querylog.json.1", "/opt/AdGuardHome/data/querylog.json"]),
    "replica": ("nas", ["/mnt/cache/appdata/adguard-home-secondary/workingdir/data/querylog.json.1",
                        "/mnt/cache/appdata/adguard-home-secondary/workingdir/data/querylog.json"]),
}
REWRITE_REASONS = (7, 9, 10, 11)  # AdGuard: Safe Search, rewrite, /etc/hosts, $dnsrewrite rule
TOOLS = re.compile(r"Steam Linux Runtime|Proton|Steamworks Common")  # Steam tools, not games

REMOTE = r'''
import datetime as dt, glob, gzip, json, os, re, shutil, socket, sqlite3, subprocess, sys, tempfile
kid, first, last = sys.argv[1:4]
start = dt.datetime.fromisoformat(first + "T00:00").astimezone()
end = dt.datetime.fromisoformat(last + "T00:00").astimezone() + dt.timedelta(days=1)
home = "/var/home/" + kid
out = {"host": socket.gethostname(), "firefox": {"visits": [], "views": []}, "kde": [], "steam": [],
       "steam_names": {}, "prism": [], "kills": [], "totals": {}, "errors": []}
iso = lambda t: t.isoformat(timespec="seconds")

def copy_db(path, d):
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(path + suffix):
            shutil.copy(path + suffix, os.path.join(d, os.path.basename(path) + suffix))
    return sqlite3.connect(os.path.join(d, os.path.basename(path)))

with tempfile.TemporaryDirectory() as d:
    for i, path in enumerate(glob.glob(home + "/.var/app/org.mozilla.firefox/config/mozilla/firefox/*/places.sqlite")):
        sub = os.path.join(d, str(i)); os.mkdir(sub)
        db = copy_db(path, sub)
        us0, us1 = int(start.timestamp() * 1e6), int(end.timestamp() * 1e6)
        for url, title, when in db.execute("SELECT p.url, p.title, v.visit_date FROM moz_historyvisits v "
                "JOIN moz_places p ON p.id=v.place_id WHERE v.visit_date >= ? AND v.visit_date < ?", (us0, us1)):
            out["firefox"]["visits"].append([iso(dt.datetime.fromtimestamp(when / 1e6).astimezone()), url, title or ""])
        try:
            for url, title, ms, created, updated in db.execute("SELECT p.url, p.title, m.total_view_time, m.created_at, "
                    "m.updated_at FROM moz_places_metadata m JOIN moz_places p ON p.id=m.place_id "
                    "WHERE m.created_at >= ? AND m.created_at < ?", (us0 // 1000, us1 // 1000)):
                out["firefox"]["views"].append([iso(dt.datetime.fromtimestamp(created / 1e3).astimezone()),
                    iso(dt.datetime.fromtimestamp(updated / 1e3).astimezone()), url, title or "", ms or 0])
        except sqlite3.OperationalError as e:
            out["errors"].append("firefox views: %s" % e)
        db.close()
    kam = home + "/.local/share/kactivitymanagerd/resources/database"
    if os.path.exists(kam):
        db = copy_db(kam, d)
        for s, agent, res in db.execute("SELECT start, initiatingAgent, targettedResource FROM ResourceEvent "
                "WHERE start >= ? AND start < ?", (int(start.timestamp()), int(end.timestamp()))):
            out["kde"].append([iso(dt.datetime.fromtimestamp(s).astimezone()), agent, res])
        db.close()

def journal(*args):
    r = subprocess.run(["journalctl", "--no-pager", "-q", "-o", "short-iso", "--since", iso(start),
                        "--until", iso(end)] + list(args), capture_output=True, text=True)
    return r.stdout.splitlines()

for line in journal("-t", "steam"):
    m = re.match(r"(\S+) \S+ steam\[\d+\]: (Adding|Removing) process (\d+) for gameID (\d+)", line)
    if m:
        out["steam"].append([m.group(1), m.group(2).lower(), m.group(4), m.group(3)])
for line in journal("-t", "org.prismlauncher.PrismLauncher.desktop"):
    if "org.prismlauncher.EntryPoint" in line:
        m = re.search(r"minecraft-([\w.\-]+)-client\.jar", line)
        out["prism"].append([line.split()[0], m.group(1) if m else "?"])

steam = home + "/.local/share/Steam"
for acf in glob.glob(steam + "/steamapps/appmanifest_*.acf"):
    txt = open(acf, errors="replace").read()
    a, n = re.search(r'"appid"\s+"(\d+)"', txt), re.search(r'"name"\s+"([^"]*)"', txt)
    if a and n:
        out["steam_names"][a.group(1)] = n.group(1)

totals = out["totals"]
totals["read_at"] = iso(dt.datetime.now().astimezone())
work = "/var/lib/timekpr/work/%s.time" % kid
if os.path.exists(work):
    txt = open(work).read()
    for key in ("TIME_SPENT_DAY", "PLAYTIME_SPENT_DAY", "LAST_CHECKED"):
        m = re.search(r"^%s = (.*)$" % key, txt, re.M)
        if m:
            totals["timekpr_" + key.lower()] = m.group(1).strip()
playtime = {}
for vdf in glob.glob(steam + "/userdata/*/config/localconfig.vdf"):
    app = None
    for line in open(vdf, errors="replace"):
        m = re.match(r'\s*"(\d+)"\s*$', line)
        if m:
            app = m.group(1)
        m = re.match(r'\s*"Playtime"\s+"(\d+)"', line)
        if m and app:
            playtime[app] = playtime.get(app, 0) + int(m.group(1))
totals["steam_minutes"] = playtime
prism = {}
for cfg in glob.glob(home + "/.var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher/instances/*/instance.cfg"):
    vals = dict(l.rstrip("\n").split("=", 1) for l in open(cfg, errors="replace") if "=" in l)
    name = vals.get("name") or os.path.basename(os.path.dirname(cfg))
    if vals.get("totalTimePlayed", "").isdigit():
        prism[name] = int(vals["totalTimePlayed"])
totals["prism_seconds"] = prism
for pga in glob.glob(home + "/.var/app/net.lutris.Lutris/data/lutris/pga.db") + glob.glob(home + "/.local/share/lutris/pga.db"):
    try:
        db = sqlite3.connect("file:%s?mode=ro" % pga, uri=True)
        totals["lutris_hours"] = {n: p for n, p in db.execute("SELECT name, playtime FROM games WHERE playtime > 0")}
        db.close()
    except sqlite3.Error as e:
        out["errors"].append("lutris: %s" % e)

day0, day1 = first, (end - dt.timedelta(days=1)).strftime("%Y-%m-%d")
for log in sorted(glob.glob("/var/log/timekpr.log*")):
    opener = gzip.open if log.endswith(".gz") else open
    with opener(log, "rt", errors="replace") as f:
        for line in f:
            if "PT processes" in line and day0 <= line[:10] <= day1:
                m = re.match(r"(\S+ \S+): killing (\d+) PT processes for uid", line)
                if m:
                    out["kills"].append([m.group(1)[:19], int(m.group(2))])
json.dump(out, sys.stdout)
'''


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def day_of(stamp):
    return stamp[:10]


def split_by_day(remote, dns_rows, days):
    """Split one PC's facts into {day: record}. dns_rows: [(iso, name, blocked, server)]."""
    rec = {d: {"dns": [], "firefox": {"visits": [], "views": []}, "kde": [], "steam": [], "prism": [], "kills": []}
           for d in days}

    def put(day, key, row, sub=None):
        if day in rec:
            (rec[day][key][sub] if sub else rec[day][key]).append(row)

    for row in dns_rows:
        put(day_of(row[0]), "dns", list(row))
    for row in remote["firefox"]["visits"]:
        put(day_of(row[0]), "firefox", row, "visits")
    for row in remote["firefox"]["views"]:
        put(day_of(row[0]), "firefox", row, "views")
    for key in ("kde", "steam", "prism", "kills"):
        for row in remote[key]:
            put(day_of(row[0]), key, row)
    for d in days:
        rec[d]["steam_names"] = remote.get("steam_names", {})
        rec[d]["host"] = remote.get("host")
    return rec


def steam_sessions(lines):
    """[(game_id, start, end, still_open)] from journal rows [iso, adding|removing, game_id, pid].
    A session starts when Steam adds a process to a game that has none, and ends when the last
    one is removed. A session with no end line ends at its last line, marked still_open."""
    active, begun, last, out = defaultdict(set), {}, {}, []
    for stamp, action, game, pid in sorted(lines, key=lambda r: r[0]):
        t = dt.datetime.fromisoformat(stamp)
        if action == "adding":
            if not active[game]:
                begun[game] = t
            active[game].add(pid)
        elif pid in active[game]:
            active[game].discard(pid)
            if not active[game]:
                out.append((game, begun.pop(game), t, False))
        last[game] = t
    for game, t in begun.items():
        out.append((game, t, last[game], True))
    return sorted(out, key=lambda r: r[1])


def merged_minutes(spans):
    total, end = 0.0, None
    for s, e in sorted(spans):
        if end is not None and s < end:
            s = end
        if e > s:
            total += (e - s).total_seconds() / 60
            end = e if end is None or e > end else end
    return total


def site_of(url):
    host = urllib.parse.urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def in_window(stamp, window):
    t = dt.datetime.fromisoformat(stamp)
    m = t.hour * 60 + t.minute
    return window is not None and window[0] <= m < window[1]


def counter_delta(today, before):
    """Per-key increase of a counter dict (play time totals)."""
    return {k: v - before.get(k, 0) for k, v in today.items() if v - before.get(k, 0) > 0}


def summarize(day, rec, prev, window, registrable, listed):
    """One row of facts for the report."""
    views = rec["firefox"]["views"]
    web = Counter()
    yt_titles = Counter()
    inside = outside = 0.0
    for created, _, url, title, ms in views:
        mins = ms / 60000
        web[site_of(url)] += mins
        if site_of(url).endswith("youtube.com") and "/watch" in url:
            yt_titles[title] += mins
        if in_window(created, window):
            inside += mins
        else:
            outside += mins
    yt = sum(v for k, v in web.items() if k.endswith("youtube.com"))
    sessions = steam_sessions(rec["steam"])
    names = rec.get("steam_names", {})
    games = Counter()
    sessions = [x for x in sessions if not TOOLS.search(names.get(x[0], ""))]
    for game, s, e, _ in sessions:
        games[names.get(game, "app " + game)] += (e - s).total_seconds() / 60
    blocked = Counter(registrable(r[1]) for r in rec["dns"] if r[2] and listed(r[1]))
    other_blocked = sum(1 for r in rec["dns"] if r[2] and not listed(r[1]))
    totals, ptot = rec.get("totals") or {}, (prev or {}).get("totals") or {}
    prism = counter_delta(totals.get("prism_seconds", {}), ptot.get("prism_seconds", {})) if ptot else {}
    steam_delta = counter_delta(totals.get("steam_minutes", {}), ptot.get("steam_minutes", {})) if ptot else {}
    pc = totals.get("timekpr_time_spent_day") if (totals.get("timekpr_last_checked") or "")[:10] == day else None
    return {
        "day": day,
        "pc_min": int(pc) / 60 if pc else None,
        "web_min": sum(web.values()), "youtube_min": yt, "web_in_window": inside, "web_outside": outside,
        "top_sites": web.most_common(4), "top_videos": yt_titles.most_common(3),
        "steam_min": merged_minutes([(s, e) for _, s, e, _ in sessions]), "games": games.most_common(4),
        "steam_counter_min": sum(steam_delta.values()) if ptot else None,
        "minecraft_min": sum(prism.values()) / 60 if ptot else None,
        "minecraft_launches": len(rec["prism"]),
        "kills": len(rec["kills"]),
        "blocked": blocked.most_common(6), "blocked_sites": len(blocked), "other_blocked": other_blocked,
        "settings": [r[2][4:] for r in rec["kde"] if r[2].startswith("kcm:")],
        "apps": Counter(r[2].split(":", 1)[1].replace(".desktop", "") for r in rec["kde"]
                        if r[2].startswith("applications:")).most_common(6),
        "lookups": len(rec["dns"]),
    }


def load_test_windows(text):
    """{kid: [(start, end, note)]} from test-windows.txt lines: kid start end note."""
    out = defaultdict(list)
    for line in text.splitlines():
        parts = line.split("#", 1)[0].split(None, 3)
        if len(parts) >= 3:
            out[parts[0]].append((dt.datetime.fromisoformat(parts[1]).astimezone(),
                                  dt.datetime.fromisoformat(parts[2]).astimezone(), parts[3] if len(parts) > 3 else ""))
    return out


def drop_tests(rows, windows):
    """(kept dns rows, number dropped): lookups inside an admin test window are not the kid's."""
    kept = [r for r in rows if not any(s <= dt.datetime.fromisoformat(r[0]) <= e for s, e, _ in windows)]
    return kept, len(rows) - len(kept)


def path_for(kid, day):
    return OUT / kid / ("%s.json.gz" % day)


def read_day(kid, day):
    p = path_for(kid, day)
    if not p.exists():
        return None
    with gzip.open(p, "rt") as f:
        return json.load(f)


def write_day(kid, day, rec):
    p = path_for(kid, day)
    p.parent.mkdir(parents=True, exist_ok=True)
    for d in (OUT, p.parent):
        os.chmod(d, 0o700)
    tmp = p.with_suffix(".tmp")
    with gzip.open(tmp, "wt") as f:
        json.dump(rec, f)
    os.chmod(tmp, 0o600)
    tmp.replace(p)


def parse_querylog_line(line):
    """(time, client ip, name, type, blocked) from one AdGuard querylog.json line, or None.
    blocked: filtered by a block rule or service; Safe Search and rewrites (YouTube restricted) are not."""
    try:
        e = json.loads(line)
    except ValueError:
        return None
    res = e.get("Result") or {}
    blocked = bool(res.get("IsFiltered")) and res.get("Reason") not in REWRITE_REASONS
    t = re.match(r"(.*?T\d\d:\d\d:\d\d)(?:\.\d+)?(.*)$", e.get("T", ""))
    if not t:
        return None
    return (dt.datetime.fromisoformat(t.group(1) + t.group(2)), e.get("IP"), (e.get("QH") or "").rstrip(".").lower(),
            e.get("QT"), blocked)


def read_querylog(host, files, ips):
    """Read the kid PCs' lines from an AdGuard server's query log files over ssh (read only).
    The API's search stops after part of the log (seen Dec 14 on both servers), the files do not."""
    pats = " ".join("-e '\"IP\":\"%s\"'" % ip for ip in ips)
    cmd = "sudo -n sh -c \"cat %s 2>/dev/null\" | grep -h -F %s | gzip -1" % (" ".join(files), pats)
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host, cmd], capture_output=True, timeout=900)
    if r.returncode not in (0, 1) or not r.stdout:
        raise RuntimeError((r.stderr.decode(errors="replace").strip() or "no output").splitlines()[-1])
    out = []
    for line in gzip.decompress(r.stdout).decode(errors="replace").splitlines():
        row = parse_querylog_line(line)
        if row and row[1] in ips:
            out.append(row)
    return out


def recent_from_api(server, after, ips):
    """Query log rows newer than `after` from the AdGuard API (same tuple as parse_querylog_line)."""
    dns_mod = _load("webgames", ROOT / "admin/kidpc-webgames-dns.py")
    api = dns_mod.AdGuard(dns_mod.load_env(dns_mod.ENV_FILE), server.upper())
    out, older = [], ""
    while True:
        q = {"limit": 500}
        if older:
            q["older_than"] = older
        rows = (api.call("/control/querylog?" + urllib.parse.urlencode(q)) or {}).get("data") or []
        if not rows:
            return out
        for e in rows:
            t = re.match(r"(.*?T\d\d:\d\d:\d\d)(?:\.\d+)?(.*)$", e["time"])
            when = dt.datetime.fromisoformat(t.group(1) + t.group(2))
            if when <= after:
                return out
            reason = str(e.get("reason", ""))
            if e.get("client") in ips:
                out.append((when, e["client"], e["question"]["name"].rstrip(".").lower(), e["question"]["type"],
                            reason.startswith("Filtered") and reason != "FilteredSafeSearch"))
        older = rows[-1]["time"]


def run_remote(kid, first, last):
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "jesse@kidpc-" + kid,
                        "sudo", "-n", "python3", "-", kid, first, last], input=REMOTE, capture_output=True, text=True,
                       timeout=600)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "ssh failed").strip().splitlines()[-1])
    return json.loads(r.stdout)


def collect(days):
    web = _load("webreport", ROOT / "admin/kidpc-web-report.py")
    today = dt.date.today()
    day_list = [(today - dt.timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    since = dt.datetime.fromisoformat(day_list[0] + "T00:00").astimezone()
    ips = web.kid_ips()
    dns = defaultdict(list)
    for server, (host, files) in LOG_FILES.items():
        try:
            rows = read_querylog(host, files, ips)
        except Exception as e:
            print("warning: %s query log: %s; DNS from it skipped" % (server, e))
            continue
        newest = max((r[0] for r in rows), default=since)
        try:  # AdGuard writes the file in batches: the newest lookups are only in the API
            rows += recent_from_api(server, newest, ips)
        except Exception as e:
            print("warning: %s API: %s; lookups after %s missing" % (server, e, newest.strftime("%F %R")))
        oldest = None
        for t, ip, name, qtype, blocked in rows:
            if qtype in ("A", "AAAA", "HTTPS") and t >= since:
                dns[ips[ip]].append((t.isoformat(timespec="seconds"), name, blocked, server))
            oldest = t if oldest is None or t < oldest else oldest
        if oldest is None or oldest > since + dt.timedelta(hours=1):
            print("note: %s log starts %s; DNS before that is gone" % (server, oldest and oldest.strftime("%F %R")))
    failed = 0
    for kid in KIDS:
        try:
            remote = run_remote(kid, day_list[0], day_list[-1])
        except Exception as e:  # PC off or asleep: keep what the files have
            print("warning: %s: %s; PC facts skipped, DNS kept" % (kid, e))
            remote, failed = None, failed + 1
        rec = split_by_day(remote or {"firefox": {"visits": [], "views": []}, "kde": [], "steam": [], "prism": [],
                                      "kills": []}, sorted(dns[kid]), day_list)
        for e in (remote or {}).get("errors", []):
            print("note: %s: %s" % (kid, e))
        for day in day_list:
            old = read_day(kid, day) or {}
            new = rec[day]
            new.update({"kid": kid, "day": day, "collected_at": dt.datetime.now().astimezone().isoformat(timespec="seconds")})
            if remote is None:  # keep the PC facts already saved
                for key in ("firefox", "kde", "steam", "prism", "kills", "steam_names", "host"):
                    if key in old:
                        new[key] = old[key]
            if remote is not None and day == day_list[-1]:
                new["totals"] = remote["totals"]
            elif "totals" in old:
                new["totals"] = old["totals"]
            if len(old.get("dns", [])) > len(new["dns"]):  # AdGuard log rolled over: keep the longer copy
                new["dns"] = old["dns"]
            write_day(kid, day, new)
        print("%s: %s" % (kid, ", ".join("%s %d lookups %d pages" % (d[5:], len(rec[d]["dns"]), len(rec[d]["firefox"]["views"]))
                                         for d in day_list)))
    return 1 if failed == len(KIDS) else 0


def fmt_min(v):
    return "-" if v is None else "%d:%02d" % divmod(int(round(v)), 60)


def report(days, kids):
    dns_mod = _load("webgames", ROOT / "admin/kidpc-webgames-dns.py")
    web = _load("webreport", ROOT / "admin/kidpc-web-report.py")
    import yaml
    group_vars = yaml.safe_load((ROOT / "ansible/group_vars/kidpcs.yml").read_text())
    block, ask = web.load_lists()

    def listed(name):
        return web.list_status(name, block, ask) == "BLOCK"

    tests = load_test_windows(TEST_WINDOWS.read_text() if TEST_WINDOWS.exists() else "")
    today = dt.date.today()
    for kid in kids:
        print("=" * 100)
        print("%s  (h:mm; web = Firefox time on page; game window from the schedule)" % kid.upper())
        print("  %-10s %5s %6s %6s %7s %7s %6s %6s %5s %7s %s" % ("day", "pc", "web", "youtube", "web-in", "web-out",
              "steam", "mcraft", "kills", "blocked", "settings pages"))
        rows = []
        for i in range(days - 1, -1, -1):
            day = (today - dt.timedelta(days=i)).isoformat()
            rec = read_day(kid, day)
            if rec is None:
                continue
            prev = read_day(kid, (today - dt.timedelta(days=i + 1)).isoformat())
            window = dns_mod.game_window(kid, dt.datetime.fromisoformat(day + "T12:00"), group_vars, None,
                                         dns_mod.school.kid_school_schedule(kid, day))
            rec["dns"], dropped = drop_tests(rec["dns"], tests.get(kid, []))
            s = summarize(day, rec, prev, window, web.registrable, listed)
            s["test_lookups"] = dropped
            rows.append(s)
            mc = s["minecraft_min"]
            print("  %-10s %5s %6s %6s %7s %7s %6s %6s %5d %7d %s" % (
                day[5:] + " " + dt.date.fromisoformat(day).strftime("%a"), fmt_min(s["pc_min"]), fmt_min(s["web_min"]),
                fmt_min(s["youtube_min"]), fmt_min(s["web_in_window"]), fmt_min(s["web_outside"]), fmt_min(s["steam_min"]),
                fmt_min(mc) if mc is not None else ("%dx" % s["minecraft_launches"] if s["minecraft_launches"] else "-"),
                s["kills"], s["blocked_sites"], ", ".join(sorted(set(s["settings"])))[:40] or "-"))
        if not rows:
            print("  no saved days; run: collect --days 8")
            continue
        print("  details:")
        for s in rows:
            bits = []
            if s["top_sites"]:
                bits.append("sites " + ", ".join("%s %s" % (k, fmt_min(v)) for k, v in s["top_sites"]))
            if s["games"]:
                bits.append("games " + ", ".join("%s %s" % (k, fmt_min(v)) for k, v in s["games"]))
            if s["blocked"]:
                bits.append("blocked (lookups) " + ", ".join("%s %d" % kv for kv in s["blocked"]))
            if s["apps"]:
                bits.append("apps " + ", ".join("%s %d" % kv for kv in s["apps"]))
            if s["test_lookups"]:
                bits.append("%d lookups in admin test windows left out" % s["test_lookups"])
            print("    %s  %s" % (s["day"][5:], " | ".join(bits) or "-"))
            for title, mins in s["top_videos"]:
                print("           video %s  %s" % (fmt_min(mins), title[:80]))
    print("\nmcraft: Prism play time from the counter difference (needs two nightly runs); 'Nx' = launches only.")
    print("steam: game sessions from the journal. pc: Timekpr's PC time, read only by the nightly run.")
    print("blocked: sites on admin/webgames-blocklist.txt [block]/[always] the PC looked up and AdGuard blocked")
    print("  (a lookup, not a visit: pages that embed a site look it up too). Ads and trackers are not counted.")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="save the day files")
    c.add_argument("--days", type=int, default=2, help="days back including today (default 2)")
    r = sub.add_parser("report", help="print the saved days")
    r.add_argument("--days", type=int, default=14)
    r.add_argument("--kid", choices=KIDS)
    a = ap.parse_args()
    if a.cmd == "collect":
        sys.exit(collect(max(1, a.days)))
    report(a.days, [a.kid] if a.kid else list(KIDS))


if __name__ == "__main__":
    main()
