#!/usr/bin/env python3
"""Weekly report for Jesse and Angela (#100): what each kid's week looked like, and up to 3 sales to try.

Data: the credit engine on each PC keeps one file per user per day (/var/lib/hawkins-credits/days/, 60 days).
`collect` copies the kids' files to local/credits/days/<kid>/<date>.json (gitignored), so a PC that is off
on Sunday still counts. It also saves minutes per website for the last 8 days to local/credits/web/<kid>/<date>.json:
Firefox tab addresses from aw-watcher-web (#94), counted only while Firefox was the kid's focused window and the
kid was not idle (this also drops most guest browsing that reached the kid's awatcher). `report` builds the week from those, plus awards from local/credits/parents.json
and the kid software catalog (catalog/software.yml).

Proposals are half PC TIME sales for the learning and making categories the kids used least. The ntfy
message has one "Apply N" button per proposal; a tap sends `apply N` to kidpcs-ctl, and kidpc-ctl.py
runs that stored proposal (nothing free-form from the phone).

Usage:
  kidpc-weekly.py collect                        copy the day files from the PCs (nightly)
  kidpc-weekly.py report [--end DATE] [--send]   print (and with --send, post and save the proposals) the
                                                 7 days ending DATE
  kidpc-weekly.py auto                           collect; on Sunday from 18:00, send the report once (the timer)
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.request

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOCAL = ROOT / "local"
DAYS = pathlib.Path(os.environ.get("KIDPC_WEEKLY_DAYS", LOCAL / "credits/days"))
PROPOSALS = pathlib.Path(os.environ.get("KIDPC_PROPOSALS", LOCAL / "credits/proposals.json"))
PARENTS = pathlib.Path(os.environ.get("KIDPC_CREDITS_DATA", LOCAL / "credits/parents.json"))
WEB = pathlib.Path(os.environ.get("KIDPC_WEEKLY_WEB", LOCAL / "credits/web"))
REPORTS = pathlib.Path(os.environ.get("KIDPC_REPORTS", LOCAL / "reports"))
SENT = LOCAL / "credits/weekly-sent.json"
ENV = LOCAL / "secrets/ntfy-kidpcs-ctl.env"
CATALOG = ROOT / "catalog/software.yml"
PCS = {"leo": "kidpc-leo", "ruby": "kidpc-ruby", "juno": "kidpc-juno"}
# Categories a sale could steer toward (learning and making). Games, tools and media players are left out.
SHELL = {"app:plasmashell", "app:org.kde.plasmashell", "app:kwin_wayland", "app:?"}   # the desktop itself
SALE_CATS = ("Art", "Music & Sound", "Animation", "Building & Designing", "Explore & Discover", "Books & Writing")

REMOTE = r"""
import glob, json, os, re
out = {"days": {}, "steam": {}}
for p in glob.glob("/var/lib/hawkins-credits/days/*/*.json"):
    date, user = p.split("/")[-2], os.path.basename(p)[:-5]
    if user == KID:
        out["days"][date] = json.load(open(p))
for p in glob.glob("/var/home/*/.local/share/Steam/steamapps/appmanifest_*.acf") + \
         glob.glob("/var/home/*/.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/appmanifest_*.acf"):
    m = re.search(r'"name"\s+"([^"]+)"', open(p, errors="replace").read())
    if m:
        out["steam"][re.sub(r"\D", "", os.path.basename(p))] = m.group(1)
out["web"] = {}
try:
    import datetime as dt, pwd, urllib.request
    conf = json.load(open("/etc/hawkins/credits.json"))
    api = "http://127.0.0.1:%d/api/0/" % (int(conf.get("aw_port_base", 20000)) + pwd.getpwnam(KID).pw_uid)
    host = json.load(urllib.request.urlopen(api + "info", timeout=10))["hostname"]
    bucket = json.load(urllib.request.urlopen(api + "buckets/", timeout=10)).get("aw-watcher-web-firefox_" + host)
    if bucket:
        first = dt.datetime.fromisoformat(bucket["created"]).astimezone().date()   # no data before the install
        today = dt.date.today()
        dates = [today - dt.timedelta(days=i) for i in range(8) if today - dt.timedelta(days=i) >= first]
        mid = lambda d: dt.datetime.combine(d, dt.time()).astimezone().isoformat()
        query = ['afk = flood(query_bucket("aw-watcher-afk_%s"));' % host,
                 'not_afk = filter_keyvals(afk, "status", ["not-afk"]);',
                 'win = flood(query_bucket("aw-watcher-window_%s"));' % host,
                 'win = filter_period_intersect(win, not_afk);',
                 'ff = filter_keyvals_regex(win, "app", "(?i)firefox");',
                 'web = flood(query_bucket("aw-watcher-web-firefox_%s"));' % host,
                 'web = filter_period_intersect(web, ff);',
                 'web = split_url_events(web);',
                 'RETURN = merge_events_by_keys(web, ["$domain"]);']
        req = urllib.request.Request(api + "query/", method="POST", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"query": query, "timeperiods": [
                                         "%s/%s" % (mid(d), mid(d + dt.timedelta(days=1))) for d in dates]}).encode())
        for d, events in zip(dates, json.load(urllib.request.urlopen(req, timeout=60))):
            sites = {}
            for e in events:
                dom = re.sub(r"^(www|m)\.", "", (e["data"].get("$domain") or "").lower())
                if "." in dom:
                    sites[dom] = sites.get(dom, 0) + round(e["duration"])
            out["web"][d.isoformat()] = sites
except Exception as e:
    out["web_err"] = "%s: %s" % (type(e).__name__, e)
print(json.dumps(out))
"""


def hm(secs):
    h, m = divmod(max(0, int(secs)) // 60, 60)
    return "%d:%02d" % (h, m)


def save(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def collect():
    names = {}
    try:
        names = json.loads((DAYS / "steam-names.json").read_text())
    except (OSError, ValueError):
        pass
    for kid, host in PCS.items():
        try:
            r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "jesse@" + host,
                                "sudo -n python3 -I -"], input="KID = %r\n" % kid + REMOTE,
                               capture_output=True, text=True, timeout=60)
            got = json.loads(r.stdout)
        except (ValueError, subprocess.TimeoutExpired):
            print("%s: not reachable, kept what we have" % host)
            continue
        for date, day in got["days"].items():
            save(DAYS / kid / (date + ".json"), day)
        for date, sites in got.get("web", {}).items():
            save(WEB / kid / (date + ".json"), sites)
        names.update(got["steam"])
        print("%s: %d days, %d days of websites%s" % (host, len(got["days"]), len(got.get("web", {})),
                                                     " (%s)" % got["web_err"] if got.get("web_err") else ""))
    save(DAYS / "steam-names.json", names)


def token(app_id):
    """Catalog id -> the part that shows up in a window's app id: 'com.sweethome3d.Sweethome3d' -> 'sweethome3d'."""
    return re.sub(r"[^a-z0-9]", "", app_id.rsplit(".", 1)[-1].lower())


def catalog():
    """[(category, name, token)] for every app in the kid catalog."""
    out = []

    def walk(cat, node):
        for i in node.get("items", []):
            src = i.get("source") or {}
            if src.get("type") in ("flatpak", "desktop") and src.get("id"):
                out.append((cat, i["name"], token(src["id"])))
        for s in node.get("subfolders", []):
            walk(cat, s)
    for c in yaml.safe_load(CATALOG.read_text())["categories"]:
        walk(c["name"], c)
    return out


def used_by(items, tok):
    norm = lambda k: re.sub(r"[^a-z0-9]", "", k.lower())  # noqa: E731
    return sum(v for k, v in items.items() if k.startswith("app:") and tok and tok in norm(k))


def game_windows(items):
    """Window items that repeat a running game: the engine counts the game process and its focused window."""
    out = {k for k in items if k.startswith("app:steam_app_") and "steam:" + k[len("app:steam_app_"):] in items}
    if "minecraft" in items:
        out.add("app:org.prismlauncher.PrismLauncher")
    return out


def nice(key, steam, cat=()):
    """Readable name. Steam ids never show raw (#145): 'app:steam_app_N' and 'steam:N' -> title or 'Steam game N'."""
    if key == "minecraft":
        return "Minecraft"
    kind, _, rest = key.partition(":")
    if kind == "app" and rest.startswith("steam_app_"):
        kind, rest = "steam", rest[len("steam_app_"):]
    if kind == "steam":
        return steam.get(rest, "Steam game " + rest)
    if kind == "app":
        return next((n for _, n, t in cat if t and used_by({key: 1}, t)), rest)
    return rest or key


def build(end, today=None):
    """(text, proposals) for the 7 days ending `end`."""
    start = end - dt.timedelta(days=6)
    try:
        steam = json.loads((DAYS / "steam-names.json").read_text())
    except (OSError, ValueError):
        steam = {}
    try:
        parents = json.loads(PARENTS.read_text())
    except (OSError, ValueError):
        parents = {}
    cat = catalog()
    week_items = {}
    out = ["# Weekly report, %s to %s" % (start.strftime("%a %b %-d"), end.strftime("%a %b %-d")), ""]
    pc_out_days = 0
    for kid in PCS:
        days, items = {}, {}
        for i in range(7):
            d = start + dt.timedelta(days=i)
            try:
                days[d] = json.loads((DAYS / kid / (d.isoformat() + ".json")).read_text())
            except (OSError, ValueError):
                continue
            for k, n in (days[d].get("names") or {}).items():     # titles the engine saw that day (#145)
                appid = k.rpartition("_")[2] if k.startswith("app:steam_app_") else k.partition(":")[2]
                if appid.isdigit() and not n.startswith("Steam game "):
                    steam.setdefault(appid, n)
            for k, v in (days[d].get("items") or {}).items():
                items[k] = items.get(k, 0) + v
                week_items[k] = week_items.get(k, 0) + v
        out.append("## %s" % kid.capitalize())
        if not days:
            out += ["No data this week.", ""]
            continue
        fun = sum(p["fun_spent"] for p in days.values())
        pc = sum(p["pc_spent"] for p in days.values())
        fun_out = sum(1 for p in days.values() if not p.get("free") and p.get("fun_left", 1) <= 0)
        pc_out = sum(1 for p in days.values() if p.get("pc_left", 1) <= 0)
        pc_out_days += pc_out
        sick = [d for d, p in days.items() if "sick" in (p.get("reason") or "")]
        awards = [a for a in parents.get("awards", []) if a.get("user") == kid
                  and start.isoformat() <= (a.get("at") or "")[:10] <= end.isoformat()]
        out.append("%d day%s with data. FUN %s (%s a day), PC %s (%s a day)." % (
            len(days), "" if len(days) == 1 else "s", hm(fun), hm(fun / len(days)), hm(pc), hm(pc / len(days))))
        line = "FUN ran out on %d day%s, PC TIME on %d." % (fun_out, "" if fun_out == 1 else "s", pc_out)
        if sick:
            line += " Sick: %s." % ", ".join(d.strftime("%a") for d in sorted(sick))
        if awards:
            line += " Awards: %d (%s)." % (len(awards), hm(sum(a.get("seconds", 0) for a in awards)))
        out.append(line)
        skip = SHELL | game_windows(items)
        top = sorted(((k, v) for k, v in items.items() if v >= 60 and k not in skip), key=lambda kv: -kv[1])[:5]
        out.append("Top: " + (", ".join("%s %s" % (nice(k, steam, cat), hm(v)) for k, v in top) or "nothing over a minute"))
        sites, web_days = {}, 0
        for i in range(7):
            try:
                got = json.loads((WEB / kid / ((start + dt.timedelta(days=i)).isoformat() + ".json")).read_text())
            except (OSError, ValueError):
                continue
            web_days += 1
            for k, v in got.items():
                sites[k] = sites.get(k, 0) + v
        if web_days:
            top = sorted(((k, v) for k, v in sites.items() if v >= 60), key=lambda kv: -kv[1])[:5]
            out.append("Websites (Firefox in front, %d day%s): " % (web_days, "" if web_days == 1 else "s") + (", ".join("%s %s" % (k, hm(v)) for k, v in top)
                                                          or "nothing over a minute"))
        out.append("By day: " + ", ".join("%s %s/%s" % (d.strftime("%a"), hm(p["fun_spent"]), hm(p["pc_spent"]))
                                         for d, p in sorted(days.items())) + " (FUN/PC)")
        out.append("")
    making = [(n, t) for c, n, t in cat if c in SALE_CATS and t]
    unused = [n for n, t in making if not used_by(week_items, t)]
    if unused:
        out.append("Not opened this week: %d of %d learning and making apps (%s%s)." % (
            len(unused), len(making), ", ".join(unused[:10]), ", ..." if len(unused) > 10 else ""))
        out.append("")
    per_cat = {}
    for c, n, t in cat:
        if c in SALE_CATS:
            per_cat.setdefault(c, []).append(t)
    ranked = sorted(per_cat, key=lambda c: (sum(used_by(week_items, t) for t in per_cat[c]), SALE_CATS.index(c)))
    mon = end + dt.timedelta(days=(7 - end.weekday()) % 7 or 7)
    proposals = []
    for n, c in enumerate(ranked[:3], 1):
        regex = "|".join(sorted({re.escape(t) for t in per_cat[c] if t}))
        argv = ["sale", "--meter", "pc", "--rate", "0.5", "--match", "app=" + regex,
                "--from", mon.isoformat(), "--to", (mon + dt.timedelta(days=6)).isoformat(), "Half PC TIME: " + c]
        proposals.append({"n": n, "argv": argv, "text": "Half PC TIME for %s apps, %s to %s (used %s this week)" % (
            c, mon.strftime("%b %-d"), (mon + dt.timedelta(days=6)).strftime("%b %-d"),
            hm(sum(used_by(week_items, t) for t in per_cat[c])))})
    out.append("## Proposed sales (tap Apply on the phone)")
    out += ["%d. %s" % (p["n"], p["text"]) for p in proposals]
    if not pc_out_days:
        out.append("Note: nobody ran out of PC TIME this week, so a PC TIME sale changes little yet. "
                   "What earns FUN is for the family meeting.")
    return "\n".join(out) + "\n", proposals


def send(text, proposals, end):
    env = dict(line.split("=", 1) for line in ENV.read_text().splitlines() if "=" in line and not line.startswith("#"))
    ctl = "%s/%s" % (env["NTFY_URL"].rstrip("/"), env["NTFY_CTL_TOPIC"])
    actions = "; ".join("http, Apply %d, %s, method=POST, headers.Authorization=Bearer %s, body=apply %d, clear=true"
                        % (p["n"], ctl, env["NTFY_BUTTON_TOKEN"], p["n"]) for p in proposals)
    body = text if len(text.encode()) < 3900 else text.encode()[:3880].decode(errors="ignore") + "\n(cut; full file on homelab)"
    req = urllib.request.Request("%s/%s" % (env["NTFY_URL"].rstrip("/"), env["NTFY_TOPIC"]), data=body.encode(), method="POST",
                                 headers={"Authorization": "Bearer " + env["NTFY_CTL_TOKEN"], "Title": "Weekly report, week to %s" % end.strftime("%b %-d"),
                                          "Markdown": "yes", "Tags": "calendar", **({"Actions": actions} if actions else {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status


def report(end, do_send):
    text, proposals = build(end)
    if do_send:   # only the sent report's buttons may apply; a preview must not replace them or reset "applied"
        save(PROPOSALS, {"week_end": end.isoformat(), "created": dt.datetime.now().isoformat(timespec="seconds"),
                         "items": proposals, "applied": []})
    REPORTS.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = REPORTS / ("weekly-%s.md" % end.isoformat())
    path.write_text(text)
    os.chmod(path, 0o600)
    print(text)
    if do_send:
        print("sent: HTTP %d" % send(text, proposals, end))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("collect")
    r = sub.add_parser("report")
    r.add_argument("--end", default=None)
    r.add_argument("--send", action="store_true")
    sub.add_parser("auto")
    a = ap.parse_args(argv)
    if a.cmd == "collect":
        collect()
        return 0
    if a.cmd == "report":
        return report(dt.date.fromisoformat(a.end) if a.end else dt.date.today(), a.send)
    collect()
    now = dt.datetime.now()
    if now.weekday() == 6 and now.hour >= 18:
        try:
            sent = json.loads(SENT.read_text()).get("last")
        except (OSError, ValueError):
            sent = None
        if sent != now.date().isoformat():
            report(now.date(), True)
            save(SENT, {"last": now.date().isoformat()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
