#!/usr/bin/env python3
"""hawkins-credits: the FUN and PC TIME meters of the kid PCs (M9, #93, docs/credits-design.md).

Runs as root every 30 seconds (hawkins-credits.timer). Stdlib only. For each tracked user:
1. Measure the seconds since the last run: game processes (same masks as Timekpr PlayTime), the
   focused window and idle state from awatcher (per-user ActivityWatch server on 127.0.0.1).
2. Charge them to the day's ledger: FUN (games, YouTube, web games) and PC TIME (everything active).
   Sales make chosen items cost less. FUN comes from the daily base first, then from the bank.
3. Enforce mode: set Timekpr's PlayTime left and time left from the ledger, and send notices.
   Observe mode: measure and log only; Timekpr and the kids see no change.
4. Write a public state file per user (for the kid's page, homelab and the wall display).

Fail closed: when awatcher is down or not genuine, an open browser counts as FUN and the whole
interval counts as active. A running game always costs FUN, focused or not.

Files:
  /etc/hawkins/credits.json               rules (ansible/credits.yml)
  /var/lib/hawkins-credits/inputs.json    from homelab: off days, sick and free days, awards, sales
  /var/lib/hawkins-credits/state/         ledgers (root only)
  /var/lib/hawkins-credits/public/<user>.json  meters, readable by all
  /var/lib/hawkins-credits/log/<date>.jsonl    one line per run and per event (14 days kept)
  /var/lib/hawkins-credits/days/<date>/<user>.json  the day's meters and every item (60 days kept, #100)
"""
import datetime as dt
import fcntl
import glob
import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
import urllib.parse
import urllib.request

CONF = os.environ.get("HAWKINS_CREDITS_CONF", "/etc/hawkins/credits.json")
VAR = os.environ.get("HAWKINS_CREDITS_VAR", "/var/lib/hawkins-credits")
TIMEKPRA = os.environ.get("TIMEKPRA", "/usr/bin/timekpra")
MAX_STEP = 90        # seconds: a longer gap (off, suspended, missed runs) counts as this much at most
SET_SLACK = 45       # seconds: do not touch Timekpr for smaller differences
LOG_DAYS = 14
DAYS_KEEP = 60                                            # days/<date>/<user>.json, for the weekly report
TK_LOG = os.environ.get("HAWKINS_TIMEKPR_LOG", "/var/log/timekpr.log")
KILL_RX = re.compile(r'killing (\d+) PT processes for uid "(\d+)"')
ASK_MAX = 2          # asks for more FUN a kid can send a day (#95)
NTFY_ENV = "/etc/hawkins/ntfy.env"                # pub-kidpcs: write kidpcs (guard.yml)
BUTTON_ENV = "/etc/hawkins/ntfy-buttons.env"      # btn-kidpcs: write kidpcs-ctl, for the answer buttons
BIG = 86400

# ---------------------------------------------------------------------------------------------
# Pure part: rules, calendar, ledger, classification. Unit tested (ansible/tests/test_credits.py).
# ---------------------------------------------------------------------------------------------


def hm(text):
    """'1615' -> 975 minutes after midnight."""
    m = re.fullmatch(r"(\d{2})(\d{2})", str(text).strip())
    if not m or int(m.group(1)) > 24 or int(m.group(2)) > 59:
        raise ValueError("bad time %r, want HHMM" % text)
    return int(m.group(1)) * 60 + int(m.group(2))


def window(text):
    """'1615-1930' -> (975, 1170) minutes. None or '' -> None."""
    if not text:
        return None
    a, b = (hm(x) for x in str(text).split("-", 1))
    if not 0 <= a < b <= 1440:
        raise ValueError("bad window %r" % text)
    return a, b


def day_kind(day, user, inputs):
    """('school' | 'offday' | 'free', reason) for a date.

    Per-user days win (sick = weekend rules, free = no FUN limit, school = force school rules),
    then all-kid days in inputs['days'] ('free' or 'school'), then off days (holidays, breaks), then
    the weekend.
    """
    iso = day.isoformat()
    own = (inputs.get("user_days", {}).get(user) or {}).get(iso)
    every = (inputs.get("days") or {}).get(iso)
    for d in (own, every):
        if d:
            kind = d.get("kind") if isinstance(d, dict) else d
            note = d.get("note", "") if isinstance(d, dict) else ""
            if kind == "sick":
                return "offday", ("sick day " + note).strip()
            if kind in ("free", "school", "offday"):
                label = {"free": "free day", "school": "school day", "offday": "no school"}[kind]
                return kind, ("%s: %s" % (label, note)) if note else label
    off = (inputs.get("offdays") or {}).get(iso)
    if off is not None:
        return "offday", off or "no school"
    if day.isoweekday() >= 6:
        return "offday", "weekend"
    return "school", "school day"


def day_rules(conf, kind, weekday):
    """Rules for the day: fun_base, fun_max, pc_cap (seconds), fun_window and pc_end (minutes)."""
    base = conf["rules"]["offday" if kind in ("offday", "free") else "school"]
    win = base["fun_window"]
    win = win.get(str(weekday)) if isinstance(win, dict) else win
    hours = base.get("pc_hours", "0000-2400")
    hours = window(hours.get(str(weekday)) if isinstance(hours, dict) else hours)
    r = {"fun_base": int(base["fun_base"]), "fun_max": int(base["fun_max"]), "pc_cap": int(base["pc_cap"]),
         "fun_window": window(win), "pc_hours": hours, "free": kind == "free"}
    if kind == "free":
        r.update(fun_base=BIG, fun_max=BIG, pc_cap=BIG)
    return r


def apply_awards(bank, user, inputs, penalties_on, bank_max):
    """Add new awards (and penalties when switched on) to the bank. Returns event dicts.

    bank: {"balance": s, "seen": [ids]}. Every award id is used once. Penalties seen while
    switched off are marked seen and never applied later (no surprise when switched on).
    """
    events = []
    seen = set(bank.setdefault("seen", []))
    for kind in ("awards", "penalties"):
        for a in inputs.get(kind) or []:
            if a.get("user") != user or not a.get("id") or a["id"] in seen:
                continue
            secs = int(a.get("seconds", 0))
            seen.add(a["id"])
            bank["seen"].append(a["id"])
            if kind == "penalties" and not penalties_on:
                events.append({"event": "penalty_ignored", "id": a["id"], "seconds": secs})
                continue
            old = bank.get("balance", 0.0)
            new = min(bank_max, old + secs) if kind == "awards" else old - secs
            bank["balance"] = new
            events.append({"event": kind[:-1], "id": a["id"], "seconds": secs, "by": a.get("by", ""),
                           "note": a.get("note", ""), "bank": new, "lost": max(0, old + secs - new) if kind == "awards" else 0})
    return events


def fun_left(led, bank, rules):
    """FUN seconds left today: the rest of the base plus what the bank may still give today."""
    extra_room = max(0, rules["fun_max"] - rules["fun_base"] - led["bank_used"])
    from_bank = min(extra_room, bank.get("balance", 0.0))   # a negative balance (penalty) cuts the base
    return max(0.0, rules["fun_base"] - led["base_used"] + from_bank)


def charge(led, bank, rules, fun_cost, pc_cost):
    """Charge FUN (base first, then bank) and PC TIME. Overage (grace, lag) is recorded, not lost."""
    from_base = min(fun_cost, max(0.0, rules["fun_base"] - led["base_used"]))
    rest = fun_cost - from_base
    room = max(0.0, min(bank.get("balance", 0.0), rules["fun_max"] - rules["fun_base"] - led["bank_used"]))
    from_bank = min(rest, room)
    led["base_used"] += from_base
    led["bank_used"] += from_bank
    led["over"] += rest - from_bank
    bank["balance"] = bank.get("balance", 0.0) - from_bank
    led["fun_spent"] += fun_cost
    led["pc_spent"] += pc_cost


def sale_rate(sales, meter, item, user, today):
    """Lowest rate of the sales that match: item is {'game': 'steam:427520'} or {'app':..., 'title':...}."""
    rate = 1.0
    for s in sales or []:
        if s.get("meter", "fun") != meter:
            continue
        users = s.get("users") or ["*"]
        if "*" not in users and user not in users:
            continue
        if s.get("from", "") > today or (s.get("to") or "9999") < today:
            continue
        m = s.get("match") or {}
        ok = bool(m)
        if "game" in m:
            ok = ok and item.get("game") == m["game"]
        if "app" in m:
            ok = ok and re.search(m["app"], item.get("app") or "", re.I) is not None
        if "title" in m:
            ok = ok and re.search(m["title"], item.get("title") or "", re.I) is not None
        if ok:
            rate = min(rate, max(0.0, float(s.get("rate", 1.0))))
    return rate


def overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def focus_seconds(windows, afk, t0, t1):
    """[(app, title, active_seconds)] in [t0, t1]: focused window time minus AFK time.

    windows, afk: [(start, end, data)] in epoch seconds. Time not covered by an AFK event counts
    as active (awatcher starts a new not-afk event after input).
    """
    afk_spans = [(a, b) for a, b, d in afk if d.get("status") == "afk"]
    out = []
    for a, b, d in windows:
        s0, s1 = max(a, t0), min(b, t1)
        if s1 <= s0:
            continue
        secs = (s1 - s0) - sum(overlap(s0, s1, x, y) for x, y in afk_spans)
        if secs > 0:
            out.append((d.get("app", ""), d.get("title", ""), secs))
    return out


def classify(conf, sales, user, today, step, games, focus, aw_ok, browser_running, active):
    """FUN and PC TIME cost of one step, and what it was spent on.

    games: ['steam:427520', 'minecraft', ...] running for this user.
    focus: [(app, title, secs)] active focused time (from focus_seconds).
    aw_ok: awatcher data is genuine and fresh. active: the user's session is the active, unlocked one.
    """
    fun_re = [re.compile(p, re.I) for p in conf.get("fun_titles", [])]
    browsers = set(conf.get("browser_apps", []))
    items = {}
    if not aw_ok:
        # Fail closed: cannot see the screen, so an open browser is FUN and all session time is active.
        focus = [("?browser" if browser_running else "?", "", step)] if active else []
    web_fun = web_cost = pc_cost = 0.0
    for app, title, secs in focus:
        is_fun = app == "?browser" or (app in browsers and any(r.search(title) for r in fun_re))
        if is_fun:
            key = "web:" + (title.rsplit(" - ", 1)[-1].split(" — ")[0].strip()[:40] if title else "unknown")
            r = sale_rate(sales, "fun", {"app": app, "title": title}, user, today)
            web_fun += secs
            web_cost += secs * r
            items[key] = items.get(key, 0.0) + secs
        else:
            items["app:" + (app or "?")] = items.get("app:" + (app or "?"), 0.0) + secs
        pc_cost += secs * sale_rate(sales, "pc", {"app": app, "title": title}, user, today)
    if games:
        rate = max(sale_rate(sales, "fun", {"game": g}, user, today) for g in games)
        fun_cost = step * rate
        pc_cost = max(pc_cost, step)          # a running game keeps PC TIME going, even when idle
        for g in games:
            items[g] = items.get(g, 0.0) + step
    else:
        fun_cost = web_cost
    return {"fun": fun_cost, "pc": pc_cost, "web_fun": web_fun, "items": items}


def targets(now, rules, led, bank, games_running, grace):
    """(playtime_left, time_left, grace_started) that Timekpr should hold now.

    The game closes `grace` seconds after FUN reaches 0 (once a day: a new game after that gets 0),
    and at the end of the FUN window. PC TIME: Timekpr locks the session at 0; open work stays.
    """
    now_min = now.hour * 60 + now.minute + now.second / 60.0
    left = fun_left(led, bank, rules)
    started = False
    if led.get("grace_until") is None:
        if left <= 0 and games_running:
            led["grace_until"] = now.timestamp() + grace
            started = True
            grace_rem = grace
        else:
            grace_rem = grace if left > 0 else 0
    else:
        grace_rem = max(0.0, led["grace_until"] - now.timestamp())
    pc_left = max(0.0, rules["pc_cap"] - led["pc_spent"])
    w = rules["fun_window"]
    if w is None or not w[0] <= now_min < w[1]:
        play = 0
    else:
        play = min(left + grace_rem, (w[1] - now_min) * 60, pc_left + grace_rem)
    return int(max(0, play)), int(min(pc_left, BIG)), started


def ampm(minutes):
    """975 -> '4:15 PM'."""
    h, m = divmod(int(minutes) % 1440, 60)
    return "%d:%02d %s" % (h % 12 or 12, m, "AM" if h < 12 else "PM")


def mins_text(n):
    """5 -> '5 mins', 1 -> '1 min' (words little kids read, #154)."""
    return "%d min%s" % (n, "" if n == 1 else "s")


def closest_due(led, sent, prefix, mins_left):
    """The one warning (15, 5 or 1 min) due now, or None. Skipped levels are marked sent: never a burst."""
    due = [m for m in (1, 5, 15) if mins_left <= m and "%s%d" % (prefix, m) not in sent]
    if not due:
        return None
    led["sent"].extend("%s%d" % (prefix, m) for m in due[1:])
    return due[0]


def notices(rules, led, left, spending, games_running, grace_started, now, enforce=True, pc_left=None):
    """New notices (key, title, body) for this run. Each key is sent once a day (#139: one voice, no stack).

    FUN notices only in enforce mode. Game-window and PC-hours warnings in every mode: Timekpr and
    hawkins-screentime enforce those today, and this engine replaces the Timekpr client's warnings.
    """
    out = []
    sent = set(led.setdefault("sent", []))
    now_min = now.hour * 60 + now.minute + now.second / 60.0
    if enforce and not rules["free"]:
        if spending and left > 0:
            mins = closest_due(led, sent, "fun", left / 60.0)
            if mins:
                out.append(("fun%d" % mins, "%s until the FUN and GAMES stop" % mins_text(mins),
                            "Games, YouTube and web games use FUN. Find a good place to stop."))
        if grace_started:
            out.append(("save", "2 mins to save your game",
                        "Then games close. Building, making and school apps still work."))
        elif left <= 0 and spending and "empty" not in sent and not games_running:
            out.append(("empty", "FUN is done for today",
                        "YouTube and web games stop in a minute or two. Building, making and school apps still work."))
    w = rules["fun_window"]
    if w and games_running and not rules["free"]:
        to_end = w[1] - now_min
        if 0 < to_end <= 15 and (not enforce or left > to_end * 60):
            mins = closest_due(led, sent, "win", to_end)
            if mins:
                out.append(("win%d" % mins, "%s until the FUN and GAMES stop" % mins_text(mins),
                            "Games close at %s. Find a good place to stop." % ampm(w[1])))
    h0, h1 = rules["pc_hours"]
    if h0 <= now_min < h1:
        to_end = h1 - now_min
        if enforce and pc_left is not None and pc_left / 60.0 < to_end:
            to_end = pc_left / 60.0                 # PC TIME runs out first: the computer locks then
        if 0 < to_end <= 15:
            mins = closest_due(led, sent, "pc", to_end)
            if mins:
                out.append(("pc%d" % mins, "%s until this computer locks" % mins_text(mins),
                            "Save your work now."))
    return [n for n in out if n[0] not in sent]


STEAM_ROOTS = (".local/share/Steam", ".steam/steam", ".var/app/com.valvesoftware.Steam/.local/share/Steam")
STEAM_KEY = re.compile(r"(?:steam:|app:steam_app_)(\d+)")


def steam_titles(home):
    """{appid: title} from the Steam library manifests in this home (#145)."""
    out = {}
    for root in STEAM_ROOTS:
        for path in glob.glob(os.path.join(home, root, "steamapps", "appmanifest_*.acf")):
            try:
                with open(path, errors="replace") as f:
                    m = re.search(r'"name"\s+"([^"]+)"', f.read())
            except OSError:
                continue
            if m:
                out[re.sub(r"\D", "", os.path.basename(path))] = m.group(1)
    return out


def item_names(items, titles):
    """Titles for Steam items, so no screen ever shows a raw id (#145).

    'steam:42910' (the game process) and 'app:steam_app_42910' (its window) -> 'Magicka'; unknown -> 'Steam game 42910'.
    """
    out = {}
    for k in items:
        m = STEAM_KEY.fullmatch(k)
        if m:
            out[k] = titles.get(m.group(1), "Steam game " + m.group(1))
    return out


def top_items(items, n=8):
    """Biggest items. A game's focused window is dropped when its process is counted: they are one game."""
    dup = {k for k in items if k.startswith("app:steam_app_") and "steam:" + k[len("app:steam_app_"):] in items}
    return sorted(([k, round(v)] for k, v in items.items() if k not in dup), key=lambda x: -x[1])[:n]


def new_ledger(today, kind, reason):
    return {"date": today, "kind": kind, "reason": reason, "fun_spent": 0.0, "pc_spent": 0.0,
            "base_used": 0.0, "bank_used": 0.0, "over": 0.0, "web_fun": 0.0, "items": {},
            "grace_until": None, "sent": [], "last": None, "aw_down": 0.0}


# ---------------------------------------------------------------------------------------------
# System part: Timekpr, processes, sessions, awatcher, notices, files.
# ---------------------------------------------------------------------------------------------


def tk_info(user):
    out = subprocess.run([TIMEKPRA, "--userinfo", user], capture_output=True, text=True, check=True, timeout=20).stdout
    return {k: int(v) for k, v in re.findall(r"^([A-Z_]+):\s*(-?\d+)\s*$", out, re.M)}


def tk_set(flag, user, secs):
    subprocess.run([TIMEKPRA, flag, user, "=", str(int(secs))], capture_output=True, check=True, timeout=20)


def game_ids(uid, masks):
    """Game ids running for uid: 'steam:<appid>', or the mask's name (lower case)."""
    found = set()
    pats = [(re.compile(m["mask"]), m["name"]) for m in masks]
    for p in glob.glob("/proc/[0-9]*"):
        try:
            if os.stat(p).st_uid != uid:
                continue
            with open(p + "/cmdline", "rb") as f:
                cmd = f.read(512).replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        for rx, name in pats:
            if rx.match(cmd):
                m = re.search(r"AppId=(\d+)", cmd)
                found.add("steam:" + m.group(1) if m else name.lower())
    return sorted(found)


def process_running(uid, names):
    for p in glob.glob("/proc/[0-9]*"):
        try:
            if os.stat(p).st_uid != uid:
                continue
            with open(p + "/comm") as f:
                if f.read().strip() in names:
                    return True
        except OSError:
            continue
    return False


def sessions(user):
    """(has_session, active_unlocked) for the user's graphical sessions."""
    out = subprocess.run(["loginctl", "list-sessions", "--no-legend"], capture_output=True, text=True).stdout
    has = active = False
    for line in out.splitlines():
        f = line.split()
        if len(f) < 3 or f[2] != user:
            continue
        props = subprocess.run(["loginctl", "show-session", f[0], "-p", "Class", "-p", "Active", "-p", "LockedHint",
                                "-p", "Type"], capture_output=True, text=True).stdout
        p = dict(x.split("=", 1) for x in props.splitlines() if "=" in x)
        if p.get("Class") != "user" or p.get("Type") not in ("wayland", "x11"):
            continue
        has = True
        if p.get("Active") == "yes" and p.get("LockedHint") != "yes":
            active = True
    return has, active


def aw_port(uid, conf):
    return int(conf.get("aw_port_base", 20000)) + uid


def aw_genuine(port, exe):
    """True when the process listening on the port runs the real awatcher binary."""
    out = subprocess.run(["ss", "-ltnpH", "sport = :%d" % port], capture_output=True, text=True).stdout
    for pid in re.findall(r"pid=(\d+)", out):
        try:
            if os.path.realpath("/proc/%s/exe" % pid) == os.path.realpath(exe):
                return True
        except OSError:
            pass
    return False


def aw_events(port, t0, t1):
    """(windows, afk) events overlapping [t0, t1] from the user's awatcher, epoch seconds."""
    base = "http://127.0.0.1:%d/api/0/buckets/" % port
    with urllib.request.urlopen(base, timeout=3) as r:
        buckets = list(json.load(r))
    q = urllib.parse.urlencode({"start": dt.datetime.fromtimestamp(t0 - 5, dt.timezone.utc).isoformat(),
                                "end": dt.datetime.fromtimestamp(t1 + 5, dt.timezone.utc).isoformat()})
    out = {}
    for kind in ("window", "afk"):
        bid = next((b for b in buckets if b.startswith("aw-watcher-%s_" % kind)), None)
        evs = []
        if bid:
            with urllib.request.urlopen(base + urllib.parse.quote(bid) + "/events?" + q, timeout=3) as r:
                for e in json.load(r):
                    a = dt.datetime.fromisoformat(e["timestamp"]).timestamp()
                    evs.append((a, a + float(e.get("duration", 0)), e.get("data", {})))
        out[kind] = evs
    return out["window"], out["afk"], any(b.startswith("aw-watcher-window_") for b in buckets)


RAMP = "\u2591" * 5 + "\u2592" * 3 + "\u2593" * 2 + "\u2588"     # light to solid shading (#154)
CENTER_HOLD = 1.2        # s between OSD sends; Plasma hides an OSD 1.8 s after the last send


def timekpr_kills():
    """{uid: kills} from the lines Timekpr added to its log since the last run (#136).

    Timekpr closes a game within a second or two, between two engine runs; its log line is the only trace:
    'killing 3 PT processes for uid "1000"'. First run, or a new log after rotation: start at the end or the
    start of the new file. Never raises.
    """
    state = os.path.join(VAR, "timekpr-log.json")
    try:
        st = os.stat(TK_LOG)
    except OSError:
        return {}
    pos = load(state, None)
    if pos is None:
        start = st.st_size
    elif pos.get("ino") == st.st_ino and pos.get("off", 0) <= st.st_size:
        start = pos["off"]
    else:
        start = 0
    out, end = {}, start
    if st.st_size > start:
        try:
            with open(TK_LOG, "rb") as f:
                f.seek(start)
                data = f.read(min(st.st_size - start, 4 << 20))
        except OSError:
            return {}
        data = data[:data.rfind(b"\n") + 1]                 # complete lines only
        end = start + len(data)
        for m in KILL_RX.finditer(data.decode(errors="replace")):
            if int(m.group(1)) > 0:
                out[int(m.group(2))] = out.get(int(m.group(2)), 0) + 1
    save(state, {"ino": st.st_ino, "off": end}, 0o644)
    return out


def closed_text(rules, left, now):
    """Why a game just closed, in words a little kid reads (#136)."""
    w = rules["fun_window"]
    now_min = now.hour * 60 + now.minute
    if not rules["free"] and w and now_min < w[0]:
        return "Games are closed now. FUN starts at %s" % ampm(w[0])
    if not rules["free"] and (not w or now_min >= w[1]):
        return "Games are closed for today"
    return "No FUN left today"


def center_shows(key):
    """How many times to send a warning as a center-of-screen message, or 0 for a popup (#154).

    5 and 1 min warnings: 2 sends (about 3 s on screen). The 2-minute save warning: 4 sends.
    """
    if key == "save":
        return 4
    if key == "closed":
        return 2
    return 2 if key and re.fullmatch(r"(fun|win|pc)[15]", key) else 0


def center_text(title):
    return "%s   %s   %s" % (RAMP, title, RAMP[::-1])


def center(user, uid, text, shows):
    """Show text in the middle of the user's screen (Plasma's on-screen display), held by sending it again
    every CENTER_HOLD s. A KWin script moves it to the middle (#154). Never waits and never raises."""
    env = {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/%d/bus" % uid, "PATH": "/usr/bin:/bin"}
    loop = ('i=0; while [ $i -lt %d ]; do timeout 5 gdbus call --session -d org.kde.plasmashell '
            '-o /org/kde/osdService -m org.kde.osdService.showText clock "$0"; i=$((i+1)); '
            '[ $i -lt %d ] && sleep %s; done; true' % (shows, shows, CENTER_HOLD))
    try:
        subprocess.Popen(["timeout", "30", "runuser", "-u", user, "--", "sh", "-c", loop, text], env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False


def notify(user, uid, title, body, ms=None, urgent=False):
    """Show a notice in the user's session. Never waits and never raises. ms: how long it shows.

    A hung or missing notification service (plasmashell crashed) once made notify-send time out,
    which aborted the run before the ledger was saved: no counting, no enforcement (QA, Dec 15).
    """
    env = {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/%d/bus" % uid, "PATH": "/usr/bin:/bin"}
    try:
        subprocess.Popen(["timeout", "20", "runuser", "-u", user, "--", "notify-send", "-a", "Screen time",
                          "-u", "critical" if urgent else "normal", "-i", "clock"] + (["-t", str(ms)] if ms else []) + [title, body], env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def dns_flush():
    """Drop the PC's DNS cache (systemd-resolved), so a block homelab just added in AdGuard (#98) takes
    hold now instead of when a cached answer expires. Never raises."""
    try:
        subprocess.run(["resolvectl", "flush-caches"], capture_output=True, timeout=5)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def read_env(path):
    env = {}
    with open(path) as f:
        for line in f:
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.strip().split("=", 1)
                env[k] = v.strip().strip('"')
    return env


def ask_files(user, uid):
    """[(path, text)] of asks the user wrote into VAR/asks (mode 1733: users create, cannot list or read).

    A file named for the user but owned by someone else is deleted unread: nobody asks for another kid.
    """
    out = []
    for path in sorted(glob.glob(os.path.join(VAR, "asks", user + ".*"))):
        try:
            st = os.lstat(path)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != uid:
                os.remove(path)
                continue
            with open(path, "rb") as f:
                text = f.read(600).decode("utf-8", "replace")
        except OSError:
            continue
        out.append((path, " ".join(text.split())[:200]))
    return out


def post_ask(user, text, summary):
    """Send a kid's ask to the parents' phones with +15, +30 and No buttons (they write kidpcs-ctl)."""
    env, btn = read_env(NTFY_ENV), read_env(BUTTON_ENV)
    url = env["NTFY_URL"].rstrip("/")
    ctl = "%s/%s" % (url, btn["NTFY_CTL_TOPIC"])
    auth = "Bearer " + btn["NTFY_BUTTON_TOKEN"]
    actions = "; ".join("http, %s, %s, method=POST, headers.Authorization=%s, body=%s, clear=true" % (label, ctl, auth, body)
                        for label, body in (("+15 min", "+15 %s Yes to your ask." % user),
                                            ("+30 min", "+30 %s Yes to your ask." % user), ("No", "no %s" % user)))
    body = "%s: %s\n%s" % (user.capitalize(), text or "(no reason given)", summary)
    req = urllib.request.Request("%s/%s" % (url, env["NTFY_TOPIC"]), data=body.encode(), headers={
        "Authorization": "Bearer " + env["NTFY_TOKEN"], "Title": "%s asks for more FUN" % user.capitalize(),
        "Priority": "3", "Tags": "raising_hand", "Actions": actions})
    with urllib.request.urlopen(req, timeout=10) as r:
        r.read()


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, data, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def log(now, rec):
    d = os.path.join(VAR, "log")
    os.makedirs(d, mode=0o700, exist_ok=True)
    rec = dict({"t": now.isoformat(timespec="seconds")}, **rec)
    with open(os.path.join(d, now.date().isoformat() + ".jsonl"), "a") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def prune_logs(now):
    cut = (now.date() - dt.timedelta(days=LOG_DAYS)).isoformat()
    for p in glob.glob(os.path.join(VAR, "log", "*.jsonl")):
        if os.path.basename(p)[:10] < cut:
            os.remove(p)
    cut = (now.date() - dt.timedelta(days=DAYS_KEEP)).isoformat()
    for p in glob.glob(os.path.join(VAR, "days", "*")):
        if os.path.basename(p)[:10] < cut:
            shutil.rmtree(p, ignore_errors=True)


def run_user(conf, inputs, user, now, kills=None):
    pw = pwd.getpwnam(user)
    uid, home = pw.pw_uid, pw.pw_dir
    today = now.date().isoformat()
    enforce = conf.get("mode") == "enforce" or user in conf.get("enforce_users", [])
    mode = "enforce" if enforce else "observe"
    led_path = os.path.join(VAR, "state", user + ".json")
    bank_path = os.path.join(VAR, "state", user + ".bank.json")
    led = load(led_path, None)
    bank = load(bank_path, {"balance": 0.0, "seen": []})
    kind, reason = day_kind(now.date(), user, inputs)
    if not led or led.get("date") != today:
        last = led.get("last") if led else None
        led = new_ledger(today, kind, reason)
        led["last"] = last
    led["kind"], led["reason"] = kind, reason                 # a sick day set mid-day applies now
    rules = day_rules(conf, kind, now.isoweekday())
    events = apply_awards(bank, user, inputs, bool(conf.get("penalties_enabled")), int(conf.get("bank_max", 10800)))
    if any(e["event"] == "award" for e in events) and fun_left(led, bank, rules) > 0:
        led["grace_until"] = None                          # new FUN: warnings and the save grace start over
        led["sent"] = [k for k in led.get("sent", []) if not k.startswith(("fun", "save", "empty"))]

    t1 = now.timestamp()
    t0 = led["last"] if led.get("last") else t1
    t0 = max(t0, t1 - MAX_STEP, dt.datetime.combine(now.date(), dt.time()).timestamp())
    step = max(0.0, t1 - t0)
    has_session, active = sessions(user)
    games = game_ids(uid, conf.get("games", []))
    port = aw_port(uid, conf)
    aw_ok, focus, note = False, [], ""
    if has_session and step > 0:
        try:
            if not aw_genuine(port, conf.get("awatcher", "/usr/local/libexec/hawkins/awatcher")):
                raise OSError("no genuine awatcher on port %d" % port)
            wins, afk, ok = aw_events(port, t0, t1)
            aw_ok = ok
            focus = focus_seconds(wins, afk, t0, t1) if active else []
        except (OSError, ValueError, KeyError) as err:
            note = str(err)[:120]
    browser = has_session and process_running(uid, set(conf.get("browser_procs", ["firefox", "firefox-bin"])))
    if has_session and not aw_ok and step > 0:
        led["aw_down"] += step
    cost = classify(conf, inputs.get("sales"), user, today, step, games, focus, aw_ok or not has_session, browser, active)
    charge(led, bank, rules, cost["fun"], cost["pc"])
    led["web_fun"] += cost["web_fun"]
    for k, v in cost["items"].items():
        led["items"][k] = led["items"].get(k, 0.0) + v
    led["last"] = t1

    play, tleft, grace_started = targets(now, rules, led, bank, bool(games), int(conf.get("grace", 120)))
    left = fun_left(led, bank, rules)
    spending = cost["fun"] > 0
    rec = {"user": user, "step": round(step, 1), "kind": kind, "games": games, "aw": aw_ok, "active": active,
           "fun": round(cost["fun"], 1), "pc": round(cost["pc"], 1), "fun_left": round(left), "play": play,
           "time": tleft, "mode": mode}
    if note:
        rec["aw_err"] = note
    if focus:
        rec["focus"] = [[a, t[:80], round(s, 1)] for a, t, s in focus]
    if enforce:
        try:
            info = tk_info(user)
            cur_play = info.get("PLAYTIME_LEFT_DAY", 0)
            if play < cur_play - 5 or abs(play - cur_play) > SET_SLACK:
                tk_set("--setplaytimeleft", user, play)
                rec["set_play"] = [cur_play, play]
            cur_time = info.get("TIME_LEFT_DAY", 0)
            h0, h1 = rules["pc_hours"]
            to_end = max(0, h1 * 60 - max(h0 * 60, now.hour * 3600 + now.minute * 60 + now.second))
            expect = min(tleft, to_end)            # Timekpr reports time left within the PC hours
            if abs(cur_time - expect) > SET_SLACK:
                tk_set("--settimeleft", user, tleft)
                rec["set_time"] = [cur_time, tleft]
        except (subprocess.SubprocessError, OSError) as err:      # includes a timekpra timeout
            rec["tk_err"] = str(err)[:120]
        # No game time left and a browser open: YouTube and web games are about to stop resolving (homelab
        # updates AdGuard within a minute). Flush the cache every 2 minutes so cached answers do not linger.
        if play == 0 and browser and t1 - led.get("dns_flush_at", 0) >= 120:
            led["dns_flush_at"] = t1
            rec["dns_flush"] = dns_flush()
    outbox = []                                    # notices go out only after the ledger is saved
    clock_only = []                                # observe mode: only the game-window and PC-hours warnings
    for key, title, body in notices(rules, led, left, spending, bool(games), grace_started, now, enforce,
                                    max(0, rules["pc_cap"] - led["pc_spent"])):
        led["sent"].append(key)
        events.append({"event": "notice", "key": key, "title": title})
        outbox.append((key, title, body))
        if key.startswith(("win", "pc")):
            clock_only.append((key, title, body))
    # A game Timekpr just closed (outside FUN hours, or no FUN left): say why, at most once a minute (#136).
    if kills and kills.get(uid) and t1 - led.get("closed_at", 0) >= 60:
        led["closed_at"] = t1
        text = closed_text(rules, left, now)
        events.append({"event": "game_closed", "title": text})
        outbox.append(("closed", text, ""))
        clock_only.append(("closed", text, ""))
    # Messages from the parents (a "no" to an ask, or anything typed with `message`), once each.
    seen = set(bank.setdefault("seen", []))
    for m in inputs.get("messages") or []:
        if m.get("user") == user and m.get("id") and m["id"] not in seen:
            bank["seen"].append(m["id"])
            events.append({"event": "message", "id": m["id"], "text": m.get("text", "")})
            outbox.append(("sticky" if m.get("sticky") else None, "From Mom and Dad", m.get("text", "")))
    # Asks for more FUN (#95): enforced users only, ASK_MAX a day. A failed send keeps the file for the next run.
    led.setdefault("asks", 0)
    if enforce:
        mm = lambda x: "%d:%02d" % divmod(int(x) // 60, 60)  # noqa: E731
        for path, text in ask_files(user, uid):
            if led["asks"] >= ASK_MAX or rules["free"]:
                os.remove(path)
                events.append({"event": "ask_refused", "text": text})
                outbox.append((None, "You asked %d times today" % ASK_MAX, "Ask again tomorrow.") if not rules["free"]
                              else (None, "Today is a free day", "There is no FUN limit today."))
                continue
            try:
                post_ask(user, text, "FUN left %s (today %s, up to %s with the bank). Bank %s. PC TIME left %s." % (
                    mm(left), mm(rules["fun_base"]), mm(rules["fun_max"]), mm(bank.get("balance", 0)),
                    mm(max(0, rules["pc_cap"] - led["pc_spent"]))))
            except (OSError, KeyError, ValueError) as err:
                rec["ask_err"] = str(err)[:120]
                break
            os.remove(path)
            led["asks"] += 1
            events.append({"event": "ask", "text": text})
            n = ASK_MAX - led["asks"]
            outbox.append((None, "Sent to Mom and Dad", "They answer on their phone. You can ask %d more time%s today."
                           % (n, "" if n == 1 else "s")))
    for e in events:
        if e["event"] == "award":
            outbox.append((None, "+%d minutes of FUN%s" % (e["seconds"] // 60, (" from " + e["by"]) if e["by"] else ""),
                           (e["note"] + " " if e["note"] else "") + "Bank: %d min. You can use up to %d min a day on top "
                           "of your base." % (e["bank"] // 60, (rules["fun_max"] - rules["fun_base"]) // 60)))
        log(now, dict(e, user=user))
    if (step and (cost["fun"] or cost["pc"])) or events or any(k in rec for k in ("set_play", "set_time", "tk_err", "aw_err", "ask_err")):
        log(now, rec)
    save(led_path, led)
    save(bank_path, bank)
    w = rules["fun_window"]
    public = {
        "user": user, "date": today, "updated": now.isoformat(timespec="seconds"), "mode": mode,
        "day": kind, "reason": reason, "free": rules["free"],
        "fun_left": round(left), "fun_spent": round(led["fun_spent"]), "fun_base": rules["fun_base"],
        "fun_max": rules["fun_max"], "pc_left": round(max(0, rules["pc_cap"] - led["pc_spent"])),
        "pc_spent": round(led["pc_spent"]), "pc_cap": rules["pc_cap"], "bank": round(bank.get("balance", 0.0)),
        "bank_used_today": round(led["bank_used"]), "over": round(led["over"]), "asks_left": max(0, ASK_MAX - led.get("asks", 0)),
        "fun_window": "%02d:%02d-%02d:%02d" % (divmod(w[0], 60) + divmod(w[1], 60)) if w else None,
        "playing": games, "awatcher_ok": aw_ok, "aw_down_today": round(led["aw_down"]),
        "top": top_items(led["items"]),
        "names": item_names(led["items"], steam_titles(home)),
        "sales": [{"note": s.get("note", ""), "rate": s.get("rate"), "meter": s.get("meter", "fun")}
                  for s in inputs.get("sales") or [] if s.get("from", "") <= today <= (s.get("to") or "9999")
                  and ("*" in (s.get("users") or ["*"]) or user in s.get("users", []))],
    }
    save(os.path.join(VAR, "public", user + ".json"), public, 0o644)
    # The day so far with every item, for the weekly report (#100). Root only; homelab copies it nightly.
    save(os.path.join(VAR, "days", today, user + ".json"),
         dict(public, items={k: round(v) for k, v in led["items"].items()}))
    if has_session:
        for key, title, body in (outbox if enforce else clock_only):
            try:
                shows = center_shows(key)
                if shows:
                    center(user, uid, center_text(title), shows)
                else:
                    notify(user, uid, title, body, 10000 if key and key.endswith("15") else None, urgent=(key == "sticky"))
            except Exception as err:  # noqa: BLE001 (a notice must never undo the run)
                log(now, {"user": user, "notify_err": str(err)[:120]})
    return rec


def main():
    conf = load(CONF, None)
    if not conf:
        print("no config at " + CONF, file=sys.stderr)
        return 1
    os.makedirs(VAR, mode=0o755, exist_ok=True)
    with open(os.path.join(VAR, ".lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return 0                                     # the last run is still going
        inputs = load(os.path.join(VAR, "inputs.json"), {})
        now = dt.datetime.now().astimezone()
        status = 0
        kills = timekpr_kills()
        for user in conf.get("users", []):
            try:
                run_user(conf, inputs, user, now, kills)
            except (KeyError, ValueError, OSError, subprocess.SubprocessError) as err:
                print("%s: %s" % (user, err), file=sys.stderr)
                log(now, {"user": user, "error": str(err)[:200]})
                status = 1
        prune_logs(now)
    return status


if __name__ == "__main__":
    sys.exit(main())
