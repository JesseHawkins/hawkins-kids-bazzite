#!/usr/bin/env python3
"""Block web game sites in AdGuard Home for each kid PC outside its game window (#80).

Runs every minute on homelab (user timer kidpc-webgames.timer, see admin/kidpc-schedule-timer.sh).
Writes one managed section at the end of the AdGuard custom filtering rules on the ORIGIN server:

    ||poki.com^$client=10.42.67.21|10.42.67.22      one line per [block] domain in webgames-blocklist.txt,
                                                     for the kid PCs outside their game window now

Inside the window the section holds no rules. The rest of the custom rules is never changed. The
section is rewritten only when it changes (at the window edges). The replica (.251) copies the
origin through adguardhome-sync in about 4 minutes.

Game windows: ansible/group_vars/kidpcs.yml and ansible/school-calendar.txt, the same source the
PCs get from timekpr.yml. Kid PCs: ansible/inventory.ini. Credentials: the homelab env file (never printed).

Usage:
  kidpc-webgames-dns.py            apply (the timer runs this)
  kidpc-webgames-dns.py --status   print windows, the managed section state and AdGuard's verdict; change nothing
  kidpc-webgames-dns.py --dry-run [--at "2026-12-14 16:20"]   print the section that would be written
"""
import argparse
import base64
import datetime
import importlib.util
import json
import pathlib
import socket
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


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


school = _load("school_calendar", ANSIBLE / "filter_plugins/school_calendar.py")
tk = _load("timekpr_filters", ANSIBLE / "filter_plugins/timekpr.py")
screentime = _load("hawkins_screentime", ANSIBLE / "files/hawkins-screentime.py")


def block_domains(text):
    """Domains of the [block] section, in file order, without duplicates."""
    out, section = [], None
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip().lower()
        if not line:
            continue
        if line.startswith("["):
            section = line.strip("[]")
        elif section == "block" and line not in out:
            out.append(line)
    return out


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


def game_window(kid, now, group_vars, calendar_text):
    """(start, end) minutes for the kid's game window on now's day, or None (no games that day)."""
    set_name = school.school_schedule(calendar_text, now.date())
    windows = tk.extract_windows(kid, group_vars.get("timekpr_schedules") or {}, group_vars["timekpr_schedule_sets"], set_name)
    return screentime.parse_window(windows[str(now.isoweekday())])


def outside_window(window, now):
    m = now.hour * 60 + now.minute
    return window is None or not window[0] <= m < window[1]


def build_section(domains, blocked):
    """Managed section. blocked: [(kid, ip), ...] outside their window now."""
    who = ", ".join("%s %s" % (k, ip) for k, ip in blocked) or "nobody (all kid PCs are inside their game window)"
    lines = [
        BEGIN,
        "! ==============================================================================",
        "! SECTION 4: KID PCs, WEB GAMES OUTSIDE THE GAME WINDOW (managed, do not edit)",
        "! Rewritten by admin/kidpc-webgames-dns.py (hawkins-kids-bazzite repo) at the",
        "! game window edges, from admin/webgames-blocklist.txt [block]. Edits are overwritten.",
        "! ==============================================================================",
        "! Blocked now: " + who,
    ]
    if blocked:
        clients = "|".join(ip for _, ip in blocked)
        lines += ["||%s^$client=%s" % (d, clients) for d in domains]
    lines.append(END)
    return lines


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
    try:
        a = [r.strip() for r in rules].index(BEGIN)
        b = [r.strip() for r in rules].index(END)
        return rules[a: b + 1]
    except ValueError:
        return None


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
    a = ap.parse_args()
    now = datetime.datetime.fromisoformat(a.at) if a.at else datetime.datetime.now()

    group_vars = yaml.safe_load((ANSIBLE / "group_vars/kidpcs.yml").read_text())
    calendar = (ANSIBLE / "school-calendar.txt").read_text()
    domains = block_domains(LIST_FILE.read_text())
    if not domains:
        sys.exit("no [block] domains in %s" % LIST_FILE)

    blocked, report = [], []
    for host, kid in kid_pcs((ANSIBLE / "inventory.ini").read_text()):
        ip = socket.gethostbyname(host)  # fails loudly: never drop a kid from the rules by accident
        win = game_window(kid, now, group_vars, calendar)
        out = outside_window(win, now)
        report.append((kid, ip, win, out))
        if out:
            blocked.append((kid, ip))
    section = build_section(domains, blocked)

    def fmt(w):
        return "no games" if w is None else "%02d:%02d-%02d:%02d" % (w[0] // 60, w[0] % 60, w[1] // 60, w[1] % 60)

    if a.dry_run:
        for kid, ip, win, out in report:
            print("%s %-5s %-15s window %s -> %s" % (now.strftime("%a %Y-%m-%d %H:%M"), kid, ip, fmt(win), "BLOCK" if out else "allow"))
        print("\n".join(section))
        return

    env = load_env(ENV_FILE)
    origin = AdGuard(env, "ORIGIN")
    if a.status:
        for kid, ip, win, out in report:
            print("%-5s %-12s window %-11s should be %s" % (kid, ip, fmt(win), "BLOCKED" if out else "allowed"))
        for which in ("ORIGIN", "REPLICA"):
            ag = AdGuard(env, which)
            sec = current_section(ag.rules())
            state = "missing" if sec is None else ("in sync" if sec == section else "differs from now")
            print("%s: managed section %s" % (which, state))
            for kid, ip, _, _ in report:
                print("  %-5s miniplay.com: %s" % (kid, ag.verdict("miniplay.com", ip)))
        return

    rules = origin.rules()
    if current_section(rules) == section:
        return
    origin.set_rules(replace_section(rules, section))
    after = origin.rules()
    if current_section(after) != section:
        sys.exit("ORIGIN did not keep the managed section")
    print("%s: %s" % (now.strftime("%Y-%m-%d %H:%M"), section[6][2:]))


if __name__ == "__main__":
    main()
