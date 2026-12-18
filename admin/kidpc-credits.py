#!/usr/bin/env python3
"""Parent side of the fun credits (M9, #96, #97): awards, sick and free days, sales, and the push to the PCs.

The engine on each PC (ansible/files/hawkins-credits.py) reads /var/lib/hawkins-credits/inputs.json.
This script builds that file from:
  local/calendars/              each kid's school calendar: breaks and holidays, same as the Timekpr schedule (#97)
  local/credits/parents.json    what Jesse and Angela set: awards, sick and free days, sales (gitignored)
and copies it to every PC over ssh (each PC gets its kid's school days). The timer runs `push` every 5 minutes, so a PC that was off
catches up. Every change command pushes at once.

Usage:
  kidpc-credits.py status                       meters of every kid now
  kidpc-credits.py push                         send inputs to the PCs (the timer runs this)
  kidpc-credits.py award KID MINUTES [NOTE...] [--by NAME] [--id ID]   FUN to the kid's bank (KID can be all); --id: a repeat with the same id is skipped
  kidpc-credits.py day KID|all DATE|today KIND [NOTE...]     KIND: sick, free, school, offday, clear
  kidpc-credits.py sale --meter fun|pc --rate 0.5 --match game=steam:427520|app=REGEX|title=REGEX
                        [--users leo,ruby] [--from DATE] [--to DATE] NOTE...
  kidpc-credits.py sales                        list sales; `unsale ID` ends one now
  kidpc-credits.py penalty KID MINUTES NOTE...   recorded; applied only when penalties are on
  kidpc-credits.py message KID TEXT... [--sticky]  a notice on the kid's PC (the phone's "no" uses it); --sticky stays until clicked
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ansible/filter_plugins"))
import school_calendar  # noqa: E402

DATA = pathlib.Path(os.environ.get("KIDPC_CREDITS_DATA", ROOT / "local/credits/parents.json"))
PCS = {"leo": "kidpc-leo", "ruby": "kidpc-ruby", "juno": "kidpc-juno"}
EXTRA = ["guest"]
REMOTE = "/var/lib/hawkins-credits/inputs.json"
KINDS = ("sick", "free", "school", "offday")


def load():
    try:
        return json.loads(DATA.read_text())
    except (OSError, ValueError):
        return {"user_days": {}, "days": {}, "awards": [], "penalties": [], "sales": []}


def save(d):
    DATA.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = DATA.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, sort_keys=True) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, DATA)


def build_inputs(d, today, kid):
    """inputs.json for the PC of kid: its school's off days, and the parents' data for every kid."""
    keep_from = (today - dt.timedelta(days=7)).isoformat()
    return {
        "generated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "offdays": school_calendar.off_days(school_calendar.kid_calendar(kid)[1],
                                            today - dt.timedelta(days=1), today + dt.timedelta(days=60)),
        "user_days": {u: {k: v for k, v in days.items() if k >= keep_from} for u, days in d.get("user_days", {}).items()},
        "days": {k: v for k, v in d.get("days", {}).items() if k >= keep_from},
        "awards": d.get("awards", []),
        "penalties": d.get("penalties", []),
        "sales": [s for s in d.get("sales", []) if (s.get("to") or "9999") >= keep_from],
        "messages": [m for m in d.get("messages", []) if m.get("at", "")[:10] >= keep_from],
    }


def ssh(host, cmd, data=None, timeout=20):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "jesse@" + host, cmd],
                          input=data, capture_output=True, text=True, timeout=timeout)


def push(d=None, quiet=False):
    d = d or load()
    bad = 0
    for kid, host in PCS.items():
        payload = json.dumps(build_inputs(d, dt.date.today(), kid), indent=1, sort_keys=True)
        try:
            r = ssh(host, "sudo -n install -D -m 0600 -o root -g root /dev/stdin %s" % REMOTE, payload)
            ok = r.returncode == 0
        except subprocess.TimeoutExpired:
            ok = False
        bad += not ok
        if not quiet or not ok:
            print("%s: %s" % (host, "pushed" if ok else "not reachable, the next push catches up"))
    return 0


def next_off(kid, today):
    """'school: NAME, next day off DATE (note)' for the status table."""
    school, text = school_calendar.kid_calendar(kid)
    days = school_calendar.off_days(text, today, today + dt.timedelta(days=366))
    nxt = min(days) if days else None
    return "school: %s; next day off: %s" % (school or "none set (every weekday is a school day)",
                                            "%s (%s)" % (nxt, days[nxt]) if nxt else "none in the calendar")


def apply_schedule_now():
    """Re-run the Timekpr schedule (game windows, PC hours) on all PCs now, in the background.

    Same job as the 00:10 timer. Used when a parent sets a day for today: the PCs follow in about
    a minute instead of at midnight.
    """
    r = subprocess.run(["systemctl", "--user", "start", "--no-block", "kidpc-schedule.service"],
                       capture_output=True, text=True)
    print("schedule: %s" % ("applying now (about a minute)" if r.returncode == 0 else
                            "could not start kidpc-schedule.service: " + (r.stderr.strip() or "?")))


def status():
    print("%-6s %-8s %-11s %9s %9s %6s %5s  %s" % ("kid", "day", "game hours", "FUN left", "PC left", "bank", "mode", "playing / watcher"))
    for kid, host in PCS.items():
        for user in [kid] + EXTRA:
            try:
                r = ssh(host, "cat /var/lib/hawkins-credits/public/%s.json" % user)
                p = json.loads(r.stdout)
            except (ValueError, subprocess.TimeoutExpired):
                if user == kid:
                    print("%-6s (no data: PC off or engine not installed)" % kid)
                continue
            if user != kid and not p.get("fun_spent") and not p.get("pc_spent"):
                continue
            mm = lambda s: "%d:%02d" % divmod(int(s) // 60, 60)  # noqa: E731
            name = user if user == kid else "%s@%s" % (user, kid)
            print("%-6s %-8s %-11s %9s %9s %6s %5s  %s%s" % (
                name, p["day"] if not p.get("free") else "free", p.get("fun_window") or "-",
                "free" if p.get("free") else mm(p["fun_left"]), mm(p["pc_left"]), mm(p["bank"]), p["mode"][:5],
                ",".join(p.get("playing") or []) or "-", "" if p.get("awatcher_ok") else "  (watcher not running)"))
            print("%-6s   reason: %s; spent FUN %s, PC %s; top: %s" % (
                "", p.get("reason"), mm(p["fun_spent"]), mm(p["pc_spent"]),
                ", ".join("%s %s" % (p.get("names", {}).get(k, k), mm(v)) for k, v in p.get("top", [])[:4]) or "-"))
            if user == kid:
                print("%-6s   %s" % ("", next_off(kid, dt.date.today())))
    return 0


def parse_date(text):
    return dt.date.today().isoformat() if text == "today" else dt.date.fromisoformat(text).isoformat()


def kids(name):
    """Users a command applies to. 'all' is the three kids; guest (visitors, tests) only by name."""
    if name == "all":
        return list(PCS)
    if name not in PCS and name not in EXTRA:
        raise SystemExit("unknown kid %r (leo, ruby, juno, guest, all)" % name)
    return [name]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("push").add_argument("--quiet", action="store_true")
    a = sub.add_parser("award")
    a.add_argument("kid")
    a.add_argument("minutes", type=int)
    a.add_argument("note", nargs="*")
    a.add_argument("--by", default="")
    a.add_argument("--id", default="", help="fixed award id: a second award with the same id is skipped (TidyQuest chores)")
    p = sub.add_parser("penalty")
    p.add_argument("kid")
    p.add_argument("minutes", type=int)
    p.add_argument("note", nargs="+")
    dy = sub.add_parser("day")
    dy.add_argument("kid")
    dy.add_argument("date")
    dy.add_argument("kind", choices=KINDS + ("clear",))
    dy.add_argument("note", nargs="*")
    s = sub.add_parser("sale")
    s.add_argument("--meter", choices=("fun", "pc"), required=True)
    s.add_argument("--rate", type=float, required=True)
    s.add_argument("--match", action="append", required=True, help="game=steam:ID | app=REGEX | title=REGEX")
    s.add_argument("--users", default="*")
    s.add_argument("--from", dest="start", default="today")
    s.add_argument("--to", default=None)
    s.add_argument("note", nargs="+")
    sub.add_parser("sales")
    mg = sub.add_parser("message")
    mg.add_argument("kid")
    mg.add_argument("text", nargs="+")
    mg.add_argument("--sticky", action="store_true", help="the notice stays on the kid's screen until clicked")
    u = sub.add_parser("unsale")
    u.add_argument("id")
    args = ap.parse_args(argv)

    if args.cmd == "status":
        return status()
    if args.cmd == "push":
        return push(quiet=args.quiet)
    d = load()
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    if args.cmd in ("award", "penalty"):
        if not 0 < args.minutes <= 240:
            raise SystemExit("minutes must be 1 to 240")
        for kid in kids(args.kid):
            aid = (getattr(args, "id", "") + "-" + kid) if getattr(args, "id", "") else uuid.uuid4().hex[:12]
            if any(x.get("id") == aid for x in d.get(args.cmd + "s", [])):
                print("already given: %s" % aid)
                continue
            d.setdefault(args.cmd + "s", []).append({"id": aid, "user": kid, "seconds": args.minutes * 60,
                                                    "by": getattr(args, "by", ""), "note": " ".join(args.note), "at": now})
            print("%s %d min for %s" % (args.cmd, args.minutes, kid))
    elif args.cmd == "day":
        day = parse_date(args.date)
        targets = d.setdefault("days", {}) if args.kid == "all" else None
        for kid in ([None] if args.kid == "all" else kids(args.kid)):
            book = targets if kid is None else d.setdefault("user_days", {}).setdefault(kid, {})
            if args.kind == "clear":
                book.pop(day, None)
            else:
                book[day] = {"kind": args.kind, "note": " ".join(args.note), "at": now}
            print("%s %s: %s" % (args.kid if kid is None else kid, day, args.kind))
        if day == dt.date.today().isoformat():
            save(d)
            apply_schedule_now()
    elif args.cmd == "sale":
        match = {}
        for m in args.match:
            k, _, v = m.partition("=")
            if k not in ("game", "app", "title") or not v:
                raise SystemExit("--match must be game=..., app=... or title=...")
            match[k] = v
        if not 0 <= args.rate <= 1:
            raise SystemExit("rate is 0 to 1 (0.5 = half price)")
        start = parse_date(args.start)
        end = args.to or (dt.date.fromisoformat(start) + dt.timedelta(days=6)).isoformat()
        sale = {"id": uuid.uuid4().hex[:8], "meter": args.meter, "rate": args.rate, "match": match,
                "users": args.users.split(","), "from": start, "to": end, "note": " ".join(args.note), "at": now}
        d.setdefault("sales", []).append(sale)
        print("sale %s: %s" % (sale["id"], json.dumps(sale)))
    elif args.cmd == "message":
        for kid in kids(args.kid):
            d.setdefault("messages", []).append({"id": uuid.uuid4().hex[:12], "user": kid, "text": " ".join(args.text)[:200],
                                                 "at": now, **({"sticky": True} if args.sticky else {})})
            print("message for %s" % kid)
    elif args.cmd == "sales":
        for s in d.get("sales", []):
            print("%s %s..%s %s x%.2f %s %s" % (s["id"], s["from"], s["to"], s["meter"], s["rate"], s["match"], s["note"]))
        return 0
    elif args.cmd == "unsale":
        for s in d.get("sales", []):
            if s["id"] == args.id:
                s["to"] = (dt.date.today() - dt.timedelta(days=1)).isoformat()
                print("ended", s["id"])
    save(d)
    return push(d)


if __name__ == "__main__":
    sys.exit(main())
