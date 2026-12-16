#!/usr/bin/env python3
"""Post the kids' blocked-site attempts to ntfy (#86).

Runs every 2 minutes on homelab (user timer kidpc-infractions.timer, see admin/kidpc-schedule-timer.sh).
Reads the AdGuard query log of both servers for the kid PCs since the last run. A blocked lookup is
an attempt when its host is a site on admin/webgames-blocklist.txt:

    [always] domain, any host under it      gambling, proxies, VPN, ...     priority 4
    [block] domain, the site itself          web games, feeds (outside game time)  priority 3
      (the domain, www. or m.; not embeds such as cdn.x.com)
    [*-services] the same, for each domain in AdGuard's service definition

One message per kid per run. A site is reported again for the same kid after 60 minutes at the
earliest. Background lookups by pages the kid opened can look like attempts (an embedded
Instagram post, for example): the message says "blocked lookups".

ntfy: local/secrets/ntfy-kidpcs.env (NTFY_URL, NTFY_TOPIC, NTFY_TOKEN; write-only user pub-kidpcs).
State: local/state/kidpc-infractions.json. The first run starts now (no replay of old log).

Usage:
  kidpc-infractions.py             check and post (the timer runs this)
  kidpc-infractions.py --dry-run [--since-min 600]   print what would be posted; change nothing
"""
import argparse
import datetime as dt
import importlib.util
import json
import pathlib
import re
import shlex
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIST_FILE = ROOT / "admin/webgames-blocklist.txt"
NTFY_ENV = ROOT / "local/secrets/ntfy-kidpcs.env"
STATE_FILE = ROOT / "local/state/kidpc-infractions.json"
REPEAT = dt.timedelta(minutes=60)
NAV_PREFIXES = ("", "www.", "m.")


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "admin" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_categories(text):
    """{domain or service id: (section, category)}. category = the last "# ..." line above the entry."""
    out, section, cat, in_comment = {}, None, "", False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("["):
            section, cat, in_comment = line.strip("[]").lower(), "", False
        elif line.startswith("#"):
            if not in_comment:  # the first line of a comment block names the group
                cat = re.sub(r"\s*\(.*$", "", line.lstrip("#").strip())  # drop notes in brackets
            in_comment = True
        elif not line:
            in_comment = False
        elif section in ("block", "always", "block-services", "always-services"):
            in_comment = False
            entry = line.split("#", 1)[0].strip().lower()
            if entry and entry not in out:
                out[entry] = (section, cat or section)
    return out


def build_index(cats, services):
    """{domain: (section, label, site)} for every listed domain and every domain of a listed service.
    site = what the kid tried (the domain, or the service name)."""
    names = {s["id"]: s.get("name") or s["id"] for s in services}
    rules = {s["id"]: s.get("rules") or [] for s in services}
    index = {}
    for entry, (section, cat) in cats.items():
        if section in ("block", "always"):
            index[entry] = (section, cat, entry)
    for entry, (section, cat) in cats.items():
        if section.endswith("services"):
            base = section.split("-")[0]
            for r in rules.get(entry, []):
                m = re.fullmatch(r"\|\|([a-z0-9.-]+)\^", r.strip())
                if m and m.group(1) not in index:
                    index[m.group(1)] = (base, cat if cat != section else "social and video apps", names.get(entry, entry))
    return index


def match(host, index):
    """(section, label, site) if host is an attempt on a listed site, else None."""
    labels = host.lower().rstrip(".").split(".")
    for i in range(len(labels) - 1):
        dom = ".".join(labels[i:])
        if dom in index:
            section, label, site = index[dom]
            prefix = ".".join(labels[:i]) + "." if i else ""
            if section == "always" or prefix in NAV_PREFIXES:
                return section, label, site
            return None
    return None


def collect(rows, index, sent, now):
    """rows: [(time, kid, host)] blocked lookups. Returns ({kid: [(time, site, label, section, count)]}, sent).
    sent: {"kid|site": iso time of the last report}."""
    hits = {}
    for t, kid, host in sorted(rows):
        m = match(host, index)
        if not m:
            continue
        section, label, site = m
        key = (kid, site)
        if key in hits:
            hits[key][4] += 1
        else:
            hits[key] = [t, site, label, section, 1]
    out, sent = {}, dict(sent)
    for (kid, site), (t, _, label, section, n) in sorted(hits.items(), key=lambda kv: kv[1][0]):
        last = sent.get("%s|%s" % (kid, site))
        if last and now - dt.datetime.fromisoformat(last) < REPEAT:
            continue
        sent["%s|%s" % (kid, site)] = now.isoformat()
        out.setdefault(kid, []).append((t, site, label, section, n))
    sent = {k: v for k, v in sent.items() if now - dt.datetime.fromisoformat(v) < dt.timedelta(days=1)}
    return out, sent


def message(kid, items):
    """(title, priority, body) for one kid."""
    lines = []
    for t, site, label, section, n in items:
        when = "all hours" if section == "always" else "outside game time"
        lines.append("%s %s (%s): blocked %s, %d lookup%s" % (t.strftime("%H:%M"), site, label, when, n, "" if n == 1 else "s"))
    prio = 4 if any(i[3] == "always" for i in items) else 3
    title = "%s: blocked %s" % (kid, items[0][1] if len(items) == 1 else "%d sites" % len(items))
    lines.append("A lookup can also come from a page that embeds the site.")
    return title, prio, "\n".join(lines)


def evidence(kid, reason):
    """Ask the kid's PC for one screenshot of whoever is at the screen. Returns a line for the alert, or ''."""
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "jesse@kidpc-" + kid,
                            "sudo -n /usr/local/libexec/hawkins-evidence @seat " + shlex.quote(reason[:250])],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    out = r.stdout.strip()
    return "\nScreenshot saved on the PC (%s), kept 7 days." % out.rsplit("-", 1)[-1][:-4] if out.startswith("/") else ""


def post(env, title, prio, body):
    req = urllib.request.Request("%s/%s" % (env["NTFY_URL"].rstrip("/"), env["NTFY_TOPIC"]), data=body.encode(),
                                 headers={"Authorization": "Bearer " + env["NTFY_TOKEN"], "Title": title,
                                          "Priority": str(prio), "Tags": "no_entry"})
    with urllib.request.urlopen(req, timeout=20) as r:
        if r.status != 200:
            raise OSError("ntfy HTTP %d" % r.status)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="print what would be posted; change nothing")
    ap.add_argument("--since-min", type=int, help="with --dry-run: look back this many minutes")
    a = ap.parse_args()
    report = _load("webreport", "kidpc-web-report.py")
    dns = _load("webgames", "kidpc-webgames-dns.py")

    now = dt.datetime.now().astimezone()
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    if a.dry_run and a.since_min:
        since = now - dt.timedelta(minutes=a.since_min)
    elif "since" in state:
        since = dt.datetime.fromisoformat(state["since"]) - dt.timedelta(seconds=30)  # overlap; repeats are filtered
    else:
        since = now
    env = dns.load_env(dns.ENV_FILE)
    services = dns.AdGuard(env, "ORIGIN").services()
    index = build_index(parse_categories(LIST_FILE.read_text()), services)
    ips = report.kid_ips()

    rows, errors = [], []
    for which in ("ORIGIN", "REPLICA"):
        try:
            rows += [(t, kid, host) for t, kid, host, blocked in report.fetch(env, since, ips, which) if blocked]
        except OSError as e:
            errors.append("%s: %s" % (which, e))
    found, sent = collect(rows, index, state.get("sent", {}), now)

    if a.dry_run:
        print("since %s: %d blocked lookups by kid PCs" % (since.strftime("%Y-%m-%d %H:%M"), len(rows)))
        for kid, items in found.items():
            title, prio, body = message(kid, items)
            print("[p%d] %s\n%s\n" % (prio, title, body))
        for e in errors:
            print("WARNING " + e)
        return 0

    ntfy = dict(l.split("=", 1) for l in NTFY_ENV.read_text().split() if "=" in l)
    for kid, items in found.items():
        title, prio, body = message(kid, items)
        if any(i[3] == "always" for i in items):          # a rule broken (gambling, proxy, VPN): evidence (#113)
            body += evidence(kid, "blocked " + ", ".join("%s (%s)" % (i[1], i[2]) for i in items if i[3] == "always"))
        post(ntfy, title, prio, body)  # fails loudly: state is not saved, the next run tries again
        print("[p%d] %s | %s" % (prio, title, body.replace("\n", " | ")))
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({"since": now.isoformat(), "sent": sent}, indent=1) + "\n")
    if errors:
        print("WARNING " + "; ".join(errors), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
