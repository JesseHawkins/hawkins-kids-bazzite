#!/usr/bin/env python3
"""Parent commands from the phone (#96): ntfy topic kidpcs-ctl -> kidpc-credits.py -> reply on kidpcs.

Type a command in the ntfy app (topic kidpcs-ctl), or tap a button on a kidpcs alert:
  help                              this list
  status                            FUN, PC TIME and bank of every kid now
  award KID|all MINUTES [note]      add FUN to the bank (1 to 240 minutes)
  sick KID|all [today|tomorrow|DATE] [note]   sick day: no-school rules
  free KID|all [DAY]                no FUN limit that day (PC hours still hold)
  offday KID|all [DAY] [note]       no-school rules ('offday all snow day')
  school KID|all [DAY]              school rules even if the calendar says otherwise
  clear KID|all [DAY]               remove a day set above
  no KID [text]                     answer a kid's ask with no (the kid gets a notice)
  apply N                           start sale N from the latest weekly report (its Apply buttons send this)
  tq approve|reject ID [ID...]      a chore tick in TidyQuest (its ntfy buttons send this, #167)
Words are not case sensitive. "+30 leo" works as "award leo 30".

Safety: a command older than 10 minutes is ignored; each message runs once (last id in
local/credits/ctl-state.json); text never reaches a shell; kid names and minutes are checked by
kidpc-credits.py. Anyone who can write to kidpcs-ctl can award FUN: only Jesse, Angela and the
button token (inside kidpcs alerts, which only the parents can read).

Config: local/secrets/ntfy-kidpcs-ctl.env (gitignored): NTFY_URL, NTFY_CTL_TOPIC, NTFY_CTL_TOKEN
(user ctl-kidpcs: read kidpcs-ctl, write kidpcs), NTFY_TOPIC (kidpcs, for replies).

Usage:
  kidpc-ctl.py listen        follow the topic (the user unit kidpc-ctl.service runs this)
  kidpc-ctl.py dry TEXT      parse only, print what would run
  kidpc-ctl.py run TEXT      run it here and print the reply (no ntfy)
"""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV = pathlib.Path(os.environ.get("KIDPC_CTL_ENV", ROOT / "local/secrets/ntfy-kidpcs-ctl.env"))
STATE = pathlib.Path(os.environ.get("KIDPC_CTL_STATE", ROOT / "local/credits/ctl-state.json"))
MAX_AGE = 600
DAY_KINDS = ("sick", "free", "offday", "school", "clear")

_spec = importlib.util.spec_from_file_location("kidpc_credits", ROOT / "admin" / "kidpc-credits.py")
kc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kc)


def day_arg(word, today):
    w = (word or "today").lower()
    if w == "today":
        return today.isoformat()
    if w == "tomorrow":
        return (today + dt.timedelta(days=1)).isoformat()
    try:
        return dt.date.fromisoformat(w).isoformat()
    except ValueError:
        raise ValueError("day must be today, tomorrow or YYYY-MM-DD, not %r" % word)


def parse(text, today=None):
    """Command text -> argv for kidpc-credits.py main(), or ['status'] / ['help']. ValueError when unclear."""
    today = today or dt.date.today()
    words = text.strip().split()
    if not words:
        raise ValueError("empty command")
    head = words[0].lower()
    m = re.fullmatch(r"\+(\d{1,3})", head)
    if m and len(words) >= 2:                                     # "+30 leo [note]"
        words = ["award", words[1], m.group(1)] + words[2:]
        head = "award"
    if head in ("help", "status") and len(words) == 1:
        return [head]
    if head == "award":
        if len(words) < 3 or not words[2].isdigit():
            raise ValueError("award KID MINUTES [note]")
        return ["award", words[1].lower(), words[2]] + words[3:]
    if head == "no":
        if len(words) < 2:
            raise ValueError("no KID [text]")
        text = " ".join(words[2:]) or "Not this time. You can ask again another day."
        return ["message", words[1].lower(), text]
    if head == "apply":
        if len(words) != 2 or not words[1].isdigit():
            raise ValueError("apply N (a sale from the weekly report)")
        return ["apply", int(words[1])]
    if head == "tq":
        if len(words) < 3 or words[1].lower() not in ("approve", "reject") or not all(w.isdigit() for w in words[2:]) or len(words) > 60:
            raise ValueError("tq approve|reject ID [ID...] (a chore tick from TidyQuest)")
        return ["tq", words[1].lower()] + [int(w) for w in words[2:]]
    if head in DAY_KINDS:                                         # "offday all [tomorrow] snow day"
        if len(words) < 2:
            raise ValueError("%s KID [today|tomorrow|YYYY-MM-DD] [note]" % head)
        rest = words[2:]
        when = rest.pop(0) if rest and re.fullmatch(r"today|tomorrow|\d{4}-\d\d-\d\d", rest[0].lower()) else None
        if rest and re.match(r"\d|to|tm", rest[0].lower()):      # "tomorow", "12/16": a date typo, not a note
            raise ValueError("day must be today, tomorrow or YYYY-MM-DD, not %r" % rest[0])
        if head == "clear" and rest:
            raise ValueError("clear KID [today|tomorrow|YYYY-MM-DD] (no note)")
        return ["day", words[1].lower(), day_arg(when, today), head] + rest
    raise ValueError("unknown command %r. Send help for the list." % words[0])


def phone_status():
    lines = []
    for kid, host in kc.PCS.items():
        try:
            p = json.loads(kc.ssh(host, "cat /var/lib/hawkins-credits/public/%s.json" % kid).stdout)
        except Exception:  # noqa: BLE001 (PC off, ssh error: say so, keep going)
            lines.append("%s: no data (PC off?)" % kid)
            continue
        mm = lambda s: "%d:%02d" % divmod(int(s) // 60, 60)  # noqa: E731
        fun = "no limit" if p.get("free") else mm(p["fun_left"])
        lines.append("%s (%s): FUN %s left, PC %s, bank %s%s" % (
            kid, p.get("reason") or p["day"], fun, mm(p["pc_left"]), mm(p["bank"]),
            ", playing " + ",".join(p["playing"]) if p.get("playing") else ""))
    return "\n".join(lines)


PROPOSALS = pathlib.Path(os.environ.get("KIDPC_PROPOSALS", kc.DATA.parent / "proposals.json"))


def apply_proposal(n, today=None):
    """Run stored weekly-report proposal n once. Only stored argv runs; the phone sends just the number."""
    today = today or dt.date.today()
    try:
        prop = json.loads(PROPOSALS.read_text())
    except (OSError, ValueError):
        return "Not done: no weekly report proposals yet"
    if (today - dt.date.fromisoformat(prop["week_end"])).days > 7:
        return "Not done: those proposals are more than a week old"
    item = next((i for i in prop.get("items", []) if i["n"] == n), None)
    if not item:
        return "Not done: no proposal %d this week" % n
    if n in prop.get("applied", []):
        return "Already applied: %s" % item["text"]
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            kc.main(item["argv"])
    except SystemExit as err:
        if err.code not in (0, None):
            return "Not done: %s" % err.code
    prop.setdefault("applied", []).append(n)
    tmp = PROPOSALS.with_suffix(".tmp")
    tmp.write_text(json.dumps(prop, indent=1) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, PROPOSALS)
    return "Done: %s" % item["text"]


def tq_act(action, ids):
    """Chore buttons (#167): TidyQuest approve or reject, then the award or the kid's notice."""
    try:
        spec = importlib.util.spec_from_file_location("kidpc_tidyquest", ROOT / "admin" / "kidpc-tidyquest.py")
        tq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tq)
        client, env = tq.make()
        return tq.act(client, env, action, ids)
    except Exception as err:  # noqa: BLE001 (a phone tap gets an answer, never a traceback)
        return "Not done: %s" % err


def execute(text, today=None):
    """Run one command. Returns the reply text. Never raises for bad input."""
    try:
        argv = parse(text, today)
    except ValueError as err:
        return "Not done: %s" % err
    if argv == ["help"]:
        return __doc__.split("\n\n")[1].strip()
    if argv == ["status"]:
        return phone_status()
    if argv[0] == "apply":
        return apply_proposal(argv[1], today)
    if argv[0] == "tq":
        return tq_act(argv[1], argv[2:])
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            kc.main(argv)
    except SystemExit as err:
        if err.code not in (0, None):
            return "Not done: %s" % err.code
    lines = [l for l in out.getvalue().splitlines() if l.strip()]
    done = [l for l in lines if not l.startswith("kidpc-")]
    late = [l.split(":")[0] for l in lines if "not reachable" in l]
    reply = "Done: " + "; ".join(done)
    if late:
        reply += "\n%s off or not reachable: it gets this within 5 min of coming on." % ", ".join(late)
    return reply


def load_env():
    env = {}
    for line in ENV.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def post(env, title, body, prio=2):
    req = urllib.request.Request("%s/%s" % (env["NTFY_URL"].rstrip("/"), env["NTFY_TOPIC"]), data=body.encode(),
                                 headers={"Authorization": "Bearer " + env["NTFY_CTL_TOKEN"], "Title": title,
                                          "Priority": str(prio), "Tags": "joystick"})
    with urllib.request.urlopen(req, timeout=15) as r:
        r.read()


def load_state():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(s):
    STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s))
    os.replace(tmp, STATE)


def handle(env, msg, state, now=None):
    """One ntfy message event. Returns the reply sent, or None when skipped."""
    now = now or time.time()
    if msg.get("event") != "message" or msg.get("id") == state.get("last_id"):
        return None
    state["last_id"] = msg["id"]
    save_state(state)                      # before running: a crash never replays a command
    if now - msg.get("time", 0) > MAX_AGE:
        return None
    text = msg.get("message", "")
    reply = execute(text)
    print("%s %r -> %s" % (dt.datetime.now().isoformat(timespec="seconds"), text[:80], reply.replace("\n", " | ")[:300]),
          flush=True)
    post(env, "kidpcs-ctl: " + text[:60], reply)
    return reply


def listen():
    env = load_env()
    backoff = 5
    while True:
        state = load_state()
        since = state.get("last_id") or "10m"
        url = "%s/%s/json?since=%s" % (env["NTFY_URL"].rstrip("/"), env["NTFY_CTL_TOPIC"], since)
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + env["NTFY_CTL_TOKEN"]})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:       # ntfy sends a keepalive every 45 s
                backoff = 5
                for line in r:
                    if line.strip():
                        handle(env, json.loads(line), state)
        except (urllib.error.URLError, OSError, ValueError) as err:
            print("stream: %s; retry in %d s" % (str(err)[:120], backoff), file=sys.stderr, flush=True)
            time.sleep(backoff)
            backoff = min(backoff * 2, 300)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["listen"]:
        listen()
    elif argv[:1] == ["dry"] and len(argv) > 1:
        try:
            print(parse(" ".join(argv[1:])))
        except ValueError as err:
            print("Not done:", err)
    elif argv[:1] == ["run"] and len(argv) > 1:
        print(execute(" ".join(argv[1:])))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
