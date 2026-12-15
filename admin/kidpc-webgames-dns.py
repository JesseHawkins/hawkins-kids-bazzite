#!/usr/bin/env python3
"""Block web games and doom-scrolling sites in AdGuard Home for the kid PCs (#80, #82, #86).

Runs every minute on homelab (user timer kidpc-webgames.timer, see admin/kidpc-schedule-timer.sh).
Writes one managed section at the end of the AdGuard custom filtering rules on the ORIGIN server, then
the same section on the REPLICA, from admin/webgames-blocklist.txt:

    [always], [always-services]   blocked at all hours for every kid PC
    [block], [block-services]     blocked for each kid PC outside its game window
    [youtube-restricted]          moderate or strict: YouTube Restricted Mode for every kid PC (DNS CNAME)
    [ask]                         not blocked

    ||poki.com^$client=10.42.67.21|10.42.67.22       a domain line
    ||tiktok.com^$client=10.42.67.21|10.42.67.22     a rule from AdGuard's "tiktok" service definition

Service IDs are expanded with AdGuard's own maintained definitions (/control/blocked_services/all).
The rest of the custom rules is never changed. The section is rewritten only when it changes (at the
window edges, or after the list changes). adguardhome-sync (NAS) copies origin to replica only every
10 minutes, so this script writes the replica too; the sync then finds the same section.

Game windows: ansible/group_vars/kidpcs.yml and each kid's school calendar (local/calendars/), the same source the
PCs get from timekpr.yml. Kid PCs: ansible/inventory.ini. Credentials: the homelab env file (never printed).

Usage:
  kidpc-webgames-dns.py            apply (the timer runs this)
  kidpc-webgames-dns.py --status   print windows, the managed section state and AdGuard's verdicts; change nothing
  kidpc-webgames-dns.py --dry-run [--at "2026-12-14 16:20"]   print the section that would be written
  kidpc-webgames-dns.py --empty juno   treat juno's FUN as used up now (test; repeat for more kids)

FUN empty (#98): a kid the credit engine enforces (public json mode "enforce") whose FUN is 0 gets the
[block] list and the [fun-empty] list (YouTube) at once, as $important rules, and that PC leaves the YouTube
Restricted Mode rewrite. Kids in observe mode: no change. The block is per PC (DNS sees the IP), so a
guest on a kid's PC follows the kid's state. A PC that does not answer: window rules only.
"""
import argparse
import base64
import datetime
import importlib.util
import json
import pathlib
import socket
import subprocess
import ssl
import sys
import urllib.parse
import urllib.request

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
ANSIBLE = ROOT / "ansible"
LIST_FILE = ROOT / "admin/webgames-blocklist.txt"
ENV_FILE = "/srv/homelab/config/secrets/adguard.env"
BEGIN = "! BEGIN hawkins-webgames"
END = "! END hawkins-webgames"
SECTIONS = ("block", "block-services", "always", "always-services", "youtube-restricted", "fun-empty", "ask")
# YouTube Restricted Mode by DNS (Google's documented method): these names answer as a CNAME to the
# restrict host. https://support.google.com/a/answer/6214622 (#86).
YT_HOSTS = ("www.youtube.com", "m.youtube.com", "youtubei.googleapis.com", "youtube.googleapis.com",
            "www.youtube-nocookie.com")
YT_MODES = {"moderate": "restrictmoderate.youtube.com", "strict": "restrict.youtube.com"}
# Names checked by --status: one per kind of entry.
PROBES = ("miniplay.com", "tiktok.com", "stake.com", "vpn.mozilla.org", "www.youtube.com", "classlink.com")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


school = _load("school_calendar", ANSIBLE / "filter_plugins/school_calendar.py")
tk = _load("timekpr_filters", ANSIBLE / "filter_plugins/timekpr.py")
screentime = _load("hawkins_screentime", ANSIBLE / "files/hawkins-screentime.py")


def parse_list(text):
    """{section: [entries in file order, no duplicates]}. Unknown section names raise ValueError."""
    out, section = {s: [] for s in SECTIONS}, None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip().lower()
        if not line:
            continue
        if line.startswith("["):
            section = line.strip("[]")
            if section not in out:
                raise ValueError("webgames-blocklist.txt line %d: unknown section %r" % (n, raw.strip()))
        elif section is None:
            raise ValueError("webgames-blocklist.txt line %d: entry before the first section" % n)
        elif line not in out[section]:
            out[section].append(line)
    return out


def service_rules(services, ids):
    """(rules in order, missing ids) for AdGuard service ids. services: /control/blocked_services/all list."""
    by_id = {s["id"]: s for s in services}
    rules, missing = [], []
    for i in ids:
        if i not in by_id:
            missing.append(i)
            continue
        for r in by_id[i].get("rules") or []:
            if r not in rules:
                rules.append(r)
    return rules, missing


def scoped(rule, ips):
    """The rule limited to the given client IPs, or None for rules that must not be copied."""
    rule = rule.strip()
    if not rule or rule.startswith(("!", "#", "@@")) or "dnsrewrite" in rule:
        return None  # comments, allow rules and DNS rewrites change answers, not just block
    return rule + ("," if "$" in rule else "$") + "client=" + "|".join(ips)


def youtube_rules(entries):
    """DNS rewrite rules (unscoped) for the [youtube-restricted] section: [] (off), ["moderate"] or ["strict"]."""
    if not entries:
        return []
    if len(entries) != 1 or entries[0] not in YT_MODES:
        raise ValueError("[youtube-restricted] takes one line: moderate or strict (got %r)" % entries)
    return ["|%s^$dnsrewrite=NOERROR;CNAME;%s" % (h, YT_MODES[entries[0]]) for h in YT_HOSTS]


def kid_pcs(inventory_text):
    """[(host, kid), ...] from the [kidpcs] group of inventory.ini."""
    out, group = [], None
    for line in inventory_text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("["):
            group = line.strip("[]")
        elif group == "kidpcs":
            parts = line.split()
            kid = dict(p.split("=", 1) for p in parts[1:] if "=" in p).get("kid")
            if kid:
                out.append((parts[0], kid))
    return out


def game_window(kid, now, group_vars, calendar_text, set_name=None):
    """(start, end) minutes for the kid's game window on now's day, or None (no games that day).

    set_name (in_school, out_of_school) wins; without it the schedule comes from calendar_text.
    """
    set_name = set_name or school.school_schedule(calendar_text, now.date())
    windows = tk.extract_windows(kid, group_vars.get("timekpr_schedules") or {}, group_vars["timekpr_schedule_sets"], set_name)
    return screentime.parse_window(windows[str(now.isoweekday())])


def outside_window(window, now):
    m = now.hour * 60 + now.minute
    return window is None or not window[0] <= m < window[1]


def fun_empty(kid, host, today, ssh_cat=None):
    """True when the credit engine enforces kid on host and the kid's FUN is used up today."""
    try:
        if ssh_cat is None:
            r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "jesse@" + host,
                                "cat /var/lib/hawkins-credits/public/%s.json" % kid],
                               capture_output=True, text=True, timeout=15)
            text = r.stdout
        else:
            text = ssh_cat(host, kid)
        p = json.loads(text)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return (p.get("mode") == "enforce" and p.get("date") == today.isoformat() and not p.get("free")
            and int(p.get("fun_left", 1)) <= 0)


def build_section(always_rules, window_rules, all_kids, blocked, rewrites=(), empty=(), empty_rules=()):
    """Managed section. Rules are unscoped AdGuard rules. all_kids and blocked: [(kid, ip), ...];
    blocked = the kid PCs outside their game window now. rewrites: $dnsrewrite rules for all kids, at all
    hours (YouTube Restricted Mode). empty: kid PCs with FUN used up; they get window_rules and empty_rules
    as $important rules, and leave the rewrites. Line 6 is the one-line state summary."""
    always_ips = [ip for _, ip in all_kids]
    # AdGuard answers a $dnsrewrite before any block, $important too (tested Dec 15): a PC with FUN used
    # up must leave the YouTube Restricted Mode rewrite, or www.youtube.com keeps resolving.
    rewrite_ips = [ip for ip in always_ips if ip not in {ip for _, ip in empty}]
    rewrite = [r + ",client=" + "|".join(rewrite_ips) for r in rewrites] if rewrite_ips else []
    window_ips = [ip for _, ip in blocked]
    always = [x for x in (scoped(r, always_ips) for r in always_rules) if x]
    seen = set(always_rules)
    window = [x for x in (scoped(r, window_ips) for r in window_rules if r not in seen) if x] if blocked else []
    empty_ips = [ip for _, ip in empty]
    important = [r + ("," if "$" in r else "$") + "important" for r in list(empty_rules) + list(window_rules)]
    fun = [x for x in (scoped(r, empty_ips) for r in important) if x] if empty else []
    who = ", ".join("%s %s" % (k, ip) for k, ip in blocked) or "nobody"
    gone = ", ".join("%s %s" % (k, ip) for k, ip in empty) or "nobody"
    return [
        BEGIN,
        "! ==============================================================================",
        "! SECTION 4: KID PCs, WEB BLOCK LIST (managed, do not edit)",
        "! Rewritten by admin/kidpc-webgames-dns.py (hawkins-kids-bazzite repo) from",
        "! admin/webgames-blocklist.txt and AdGuard's blocked-service lists. Edits are overwritten.",
        "! ==============================================================================",
        "! Outside the game window now: %s. FUN used up: %s. Rules: %d always, %d outside the window, %d FUN empty, %d rewrites." % (
            who, gone, len(always), len(window), len(fun), len(rewrite)),
        *rewrite,
        *always,
        *window,
        *fun,
        END,
    ]


def replace_section(rules, section):
    """Rules with the managed section replaced (or appended at the end). Raises on broken markers."""
    starts = [i for i, r in enumerate(rules) if r.strip() == BEGIN]
    ends = [i for i, r in enumerate(rules) if r.strip() == END]
    if not starts and not ends:
        base = list(rules)
        while base and not base[-1].strip():
            base.pop()
        return base + ["!"] + section
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        raise ValueError("managed section markers are broken: %d BEGIN, %d END" % (len(starts), len(ends)))
    return rules[: starts[0]] + section + rules[ends[0] + 1:]


def current_section(rules):
    stripped = [r.strip() for r in rules]
    if BEGIN not in stripped or END not in stripped:
        return None
    return rules[stripped.index(BEGIN): stripped.index(END) + 1]


class AdGuard:
    def __init__(self, env, which):
        self.base = env["ADGUARD_%s_URL" % which].rstrip("/")
        self.token = base64.b64encode(("%s:%s" % (env["ADGUARD_%s_USER" % which], env["ADGUARD_%s_PASS" % which])).encode()).decode()
        ctx = ssl.create_default_context()
        ctx.check_hostname = False  # homelab LAN, self-signed certificate
        ctx.verify_mode = ssl.CERT_NONE
        self.ctx = ctx

    def call(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, headers={"Authorization": "Basic " + self.token, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, context=self.ctx, timeout=30) as r:
            raw = r.read()
        return json.loads(raw) if raw.strip() else None

    def rules(self):
        return list(self.call("/control/filtering/status").get("user_rules") or [])

    def set_rules(self, rules):
        self.call("/control/filtering/set_rules", {"rules": rules})

    def services(self):
        return list(self.call("/control/blocked_services/all").get("blocked_services") or [])

    def verdict(self, name, client):
        q = urllib.parse.urlencode({"name": name, "client": client})
        return self.call("/control/filtering/check_host?" + q).get("reason")


def load_env(path):
    env = {}
    for line in pathlib.Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip("'\"")
    return env


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--status", action="store_true", help="print state and AdGuard verdicts, change nothing")
    ap.add_argument("--dry-run", action="store_true", help="print the section that would be written")
    ap.add_argument("--at", help='pretend the time is "YYYY-MM-DD HH:MM" (with --dry-run or for a test)')
    ap.add_argument("--empty", action="append", default=[], metavar="KID", help="treat KID's FUN as used up (test)")
    a = ap.parse_args()
    now = datetime.datetime.fromisoformat(a.at) if a.at else datetime.datetime.now()

    group_vars = yaml.safe_load((ANSIBLE / "group_vars/kidpcs.yml").read_text())
    lists = parse_list(LIST_FILE.read_text())
    if not lists["block"] or not lists["always"]:
        sys.exit("no [block] or [always] domains in %s" % LIST_FILE)

    kids, blocked, report, empty = [], [], [], []
    for host, kid in kid_pcs((ANSIBLE / "inventory.ini").read_text()):
        ip = socket.gethostbyname(host)  # fails loudly: never drop a kid from the rules by accident
        win = game_window(kid, now, group_vars, None, school.kid_school_schedule(kid, now.date()))
        out = outside_window(win, now)
        kids.append((kid, ip))
        report.append((kid, ip, win, out))
        if out:
            blocked.append((kid, ip))
        if kid in a.empty or fun_empty(kid, host, now.date()):
            empty.append((kid, ip))

    env = load_env(ENV_FILE)
    origin = AdGuard(env, "ORIGIN")
    services = origin.services()
    if not services:
        sys.exit("AdGuard returned no blocked-service definitions; keeping the current section")
    always_svc, miss_a = service_rules(services, lists["always-services"])
    window_svc, miss_w = service_rules(services, lists["block-services"])
    missing = miss_a + miss_w
    always_rules = ["||%s^" % d for d in lists["always"]] + always_svc
    window_rules = ["||%s^" % d for d in lists["block"]] + window_svc
    empty_rules = ["||%s^" % d for d in lists["fun-empty"]]
    section = build_section(always_rules, window_rules, kids, blocked, youtube_rules(lists["youtube-restricted"]),
                            empty, empty_rules)
    warn = ("WARNING: unknown AdGuard service ids, skipped: %s" % ", ".join(missing)) if missing else ""

    def fmt(w):
        return "no games" if w is None else "%02d:%02d-%02d:%02d" % (w[0] // 60, w[0] % 60, w[1] // 60, w[1] % 60)

    if a.dry_run:
        for kid, ip, win, out in report:
            print("%s %-5s %-15s window %s -> %s%s" % (now.strftime("%a %Y-%m-%d %H:%M"), kid, ip, fmt(win),
                  "BLOCK" if out else "allow", ", FUN used up: BLOCK games and YouTube" if (kid, ip) in empty else ""))
        if warn:
            print(warn)
        print("\n".join(section))
        return

    if a.status:
        for kid, ip, win, out in report:
            print("%-5s %-12s window %-11s outside now: %s" % (kid, ip, fmt(win), "yes" if out else "no"))
        print(section[6][2:])
        if warn:
            print(warn)
        for which in ("ORIGIN", "REPLICA"):
            ag = AdGuard(env, which)
            sec = current_section(ag.rules())
            print("%s: managed section %s" % (which, "missing" if sec is None else ("in sync" if sec == section else "differs from now")))
            for name in PROBES:
                print("  %-14s %s" % (name, "  ".join("%s=%s" % (k, ag.verdict(name, ip)) for k, ip in kids)))
        return

    # Write the origin, then the replica. adguardhome-sync copies origin to replica only every 10 min
    # (NAS cron); writing the replica too makes both change within the minute. The next sync then
    # finds the same section there (#86).
    failed = []
    for which in ("ORIGIN", "REPLICA"):
        try:
            ag = origin if which == "ORIGIN" else AdGuard(env, which)
            rules = ag.rules()
            if current_section(rules) == section:
                continue
            ag.set_rules(replace_section(rules, section))
            if current_section(ag.rules()) != section:
                raise RuntimeError("did not keep the managed section")
            print("%s %s: %s" % (now.strftime("%Y-%m-%d %H:%M"), which, section[6][2:]))
        except (OSError, RuntimeError, ValueError) as e:
            if which == "ORIGIN":
                sys.exit("ORIGIN: %s" % e)  # the replica follows the origin; stop here
            failed.append("%s: %s" % (which, e))
    if warn:
        print(warn)
    if failed:
        sys.exit("; ".join(failed))  # the replica catches up at the next sync


if __name__ == "__main__":
    main()
