#!/usr/bin/env python3
"""Chores earn FUN (#167): TidyQuest ticks -> parents approve on ntfy -> FUN award on the kid's PC.

TidyQuest runs with strict mode on, so a kid's tick is "pending". This bridge (a user service on homelab)
polls TidyQuest's admin API every POLL s and:
  new pending tick   one ntfy message on kidpcs with the chore in plain words and Approve / Reject buttons.
                     At most MAX_SINGLE (10) per kid per 5 min; more go into one digest with Approve all / Reject all.
  tick now approved  (by a button or by a parent in the TidyQuest app) FUN award, 1 coin = 1 minute, exactly once
                     (award id tq-<id>-<kid>); the kid's PC shows "+N minutes of FUN"; the ntfy message is replaced.
  tick gone          (rejected) the box is un-ticked by TidyQuest; the kid gets a notice that stays until clicked.
The buttons send `tq approve IDS` / `tq reject IDS` to kidpcs-ctl; kidpc-ctl.py calls act() below.
Safety: nothing is awarded unless TidyQuest itself says the tick is approved. A TidyQuest or ntfy error never
counts as a rejection: the item stays tracked and the next poll tries again.

Usage:
  kidpc-tidyquest.py run      follow TidyQuest (the user unit kidpc-tidyquest.service runs this)
  kidpc-tidyquest.py poll     one pass, print what happened
  kidpc-tidyquest.py status   what is pending and tracked

Config (gitignored): local/secrets/tidyquest.env: TQ_URL, TQ_HOST (Host header for caddy-nas), TQ_USER, TQ_PASS
(a TidyQuest admin account named bridge). ntfy settings come from local/secrets/ntfy-kidpcs-ctl.env.
State: local/credits/tq-state.json.
"""
import contextlib
import datetime as dt
import fcntl
import importlib.util
import io
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
TQ_ENV = pathlib.Path(os.environ.get("KIDPC_TQ_ENV", ROOT / "local/secrets/tidyquest.env"))
NTFY_ENV = pathlib.Path(os.environ.get("KIDPC_CTL_ENV", ROOT / "local/secrets/ntfy-kidpcs-ctl.env"))
STATE = pathlib.Path(os.environ.get("KIDPC_TQ_STATE", ROOT / "local/credits/tq-state.json"))
TOKEN = STATE.with_name("tq-token")      # shared by the service and the phone commands: TidyQuest allows 20 logins per 15 min
POLL = int(os.environ.get("KIDPC_TQ_POLL", "20"))
MAX_SINGLE = int(os.environ.get("KIDPC_TQ_MAX_SINGLE", "10"))   # single messages per kid per WINDOW; the rest go into a digest
WINDOW = 300
DOWN_ALERT = 900         # TidyQuest or ntfy unreachable this long: one alert

_spec = importlib.util.spec_from_file_location("kidpc_credits", ROOT / "admin" / "kidpc-credits.py")
kc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kc)


def read_env(path):
    env = {}
    for line in pathlib.Path(path).read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


class TQ:
    """TidyQuest admin API. Logs in once and keeps the token (login is rate limited to 20 per 15 min)."""

    def __init__(self, env):
        self.url, self.host = env["TQ_URL"].rstrip("/"), env.get("TQ_HOST", "")
        self.user, self.pw, self.last_login = env["TQ_USER"], env["TQ_PASS"], 0.0
        try:
            self.token = TOKEN.read_text().strip() or None
        except OSError:
            self.token = None

    def call(self, method, path, body=None, retry=True):
        headers = {"Content-Type": "application/json"}
        if self.host:
            headers["Host"] = self.host
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(self.url + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as err:
            if err.code == 401 and retry and path != "/api/auth/login":
                self.login()
                return self.call(method, path, body, retry=False)
            try:
                return err.code, json.loads(err.read() or b"null")
            except ValueError:
                return err.code, None

    def login(self):
        self.token = None
        if time.time() - self.last_login < 60:
            raise RuntimeError("TidyQuest login throttled: tried less than 60 s ago")
        self.last_login = time.time()
        st, d = self.call("POST", "/api/auth/login", {"username": self.user, "password": self.pw}, retry=False)
        if st != 200 or not d or "token" not in d:
            raise RuntimeError("TidyQuest login failed (%s)" % st)
        self.token = d["token"]
        TOKEN.parent.mkdir(parents=True, exist_ok=True)
        tmp = TOKEN.with_suffix(".tmp")
        tmp.write_text(self.token)
        os.chmod(tmp, 0o600)
        os.replace(tmp, TOKEN)

    def get(self, path):
        st, d = self.call("GET", path)
        if st != 200:
            raise RuntimeError("TidyQuest %s -> %s" % (path, st))
        return d


# ---- state ----

def load_state():
    try:
        s = json.loads(STATE.read_text())
    except (OSError, ValueError):
        s = {}
    for k, v in (("pending", {}), ("done", []), ("sent", {}), ("digests", {}), ("down_since", None), ("down_alerted", False)):
        s.setdefault(k, v)
    return s


def save_state(s):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    s["done"] = s["done"][-500:]
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, STATE)


@contextlib.contextmanager
def locked():
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with open(str(STATE) + ".lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


# ---- ntfy ----

def ntfy(env, seq, title, body, actions=None, prio=3, tags="broom"):
    """Publish (or replace, same seq) a message on kidpcs. Raises on failure."""
    headers = {"Authorization": "Bearer " + env["NTFY_CTL_TOKEN"], "Title": title, "Priority": str(prio), "Tags": tags}
    if actions:
        headers["Actions"] = actions
    url = "%s/%s/%s" % (env["NTFY_URL"].rstrip("/"), env["NTFY_TOPIC"], urllib.parse.quote(seq))
    req = urllib.request.Request(url, data=body.encode(), method="POST", headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        r.read()


def button(env, label, text):
    ctl = "%s/%s" % (env["NTFY_URL"].rstrip("/"), env["NTFY_CTL_TOPIC"])
    return "http, %s, %s, method=POST, headers.Authorization=Bearer %s, body=%s, clear=true" % (
        label.replace(",", ""), ctl, env["NTFY_BUTTON_TOKEN"], text)


def local_time(iso):
    try:
        t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
        return t.strftime("%-I:%M %p")
    except (ValueError, AttributeError):
        return ""


def minutes_of(coins):
    return max(0, min(240, int(coins)))


def item_texts(it):
    what = "%s did: %s" % (it["name"], it["task"])
    where = "%s, worth %d FUN min" % (it["room"], minutes_of(it["coins"])) if it["coins"] else "%s, worth no FUN (0 coins)" % it["room"]
    when = local_time(it.get("at", ""))
    extra = "\nShared chore: check it in TidyQuest." if it.get("mode") not in (None, "first") else ""
    return what, "%s%s%s" % (where, (". Ticked at " + when) if when else "", extra)


# ---- the work ----

def kid_of(username):
    u = (username or "").lower()
    return u if u in kc.PCS else None


def run_kc(argv):
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            kc.main(argv)
    except SystemExit as err:
        if err.code not in (0, None):
            raise RuntimeError(str(err.code))
    return out.getvalue()


def announce(env, st, new, now):
    """Send ntfy for new pending items. Singles first (up to the 10 per kid per 5 min), the rest as one digest per kid."""
    by_kid = {}
    for it in new:
        by_kid.setdefault(it["kid"], []).append(it)
    for kid, items in by_kid.items():
        items.sort(key=lambda i: i["id"])
        st["sent"][kid] = [t for t in st["sent"].get(kid, []) if now - t < WINDOW]
        room = max(0, MAX_SINGLE - len(st["sent"][kid]))
        singles, rest = items[:room], items[room:]
        for it in singles:
            what, body = item_texts(it)
            mins = minutes_of(it["coins"])
            actions = "; ".join([button(env, "Approve +%d" % mins if mins else "Approve", "tq approve %d" % it["id"]),
                                 button(env, "Reject", "tq reject %d" % it["id"])])
            try:
                ntfy(env, "tq-%d" % it["id"], what, body, actions)
            except (OSError, urllib.error.URLError):
                continue                                      # not sent: not tracked, tried again next poll
            st["pending"][str(it["id"])] = it
            st["sent"][kid].append(now)
        if rest:
            ids = " ".join(str(i["id"]) for i in rest)
            total = sum(minutes_of(i["coins"]) for i in rest)
            lines = "\n".join("- %s (+%d)" % (i["task"], minutes_of(i["coins"])) for i in rest)
            seq = "tq-d-%d" % rest[0]["id"]
            title = "%s ticked %d more chores (+%d FUN min if all approved)" % (rest[0]["name"], len(rest), total)
            actions = "; ".join([button(env, "Approve all %d" % len(rest), "tq approve " + ids), button(env, "Reject all", "tq reject " + ids)])
            try:
                ntfy(env, seq, title, lines, actions)
            except (OSError, urllib.error.URLError):
                continue
            for i in rest:
                st["pending"][str(i["id"])] = dict(i, digest=seq)
            st["digests"][seq] = {"ids": [i["id"] for i in rest], "title": title}


def settle(env, st, cid, it, approved, hist):
    """An item we tracked left TidyQuest's pending list. Award or tell the kid, then replace the ntfy message."""
    what, _ = item_texts(it)
    if approved:
        mins = minutes_of(hist.get("coinsEarned", it["coins"]))
        if mins:
            run_kc(["award", "--by", "Mom and Dad", "--id", "tq-%d" % cid, it["kid"], str(mins), "Chore approved: %s." % it["task"]])
        result, tags = "Approved: %s (+%d FUN min)" % (what, mins), "white_check_mark"
    else:
        run_kc(["message", "--sticky", it["kid"], "Not accepted yet: %s. Please do it again and tick it when it is done." % it["task"]])
        result, tags = "Rejected: %s" % what, "x"
    try:
        ntfy(env, "tq-%d" % cid, result, "Handled. The box in TidyQuest is %s." % ("ticked" if approved else "unticked"), None, 2, tags)
    except (OSError, urllib.error.URLError):
        pass                                                  # cosmetic: the award or notice above already happened
    st["done"].append(cid)
    del st["pending"][str(cid)]
    seq = it.get("digest")
    if seq and seq in st["digests"] and not any(str(i) in st["pending"] for i in st["digests"][seq]["ids"]):
        try:
            ntfy(env, seq, "Handled: " + st["digests"][seq]["title"], "Every chore in this group is handled.", None, 2, "white_check_mark")
        except (OSError, urllib.error.URLError):
            pass
        del st["digests"][seq]


def poll(tq, env, now=None):
    """One pass. Returns a list of strings describing what happened."""
    now = now or time.time()
    log = []
    with locked():
        st = load_state()
        try:
            pend = tq.get("/api/completions/pending")["pending"]
            hist = {h["id"]: h for h in tq.get("/api/history?limit=100")["history"]}
            strict = tq.get("/api/users/strict-mode-config").get("strictMode")
        except (RuntimeError, OSError, ValueError, KeyError) as err:
            st["down_since"] = st["down_since"] or now
            if now - st["down_since"] >= DOWN_ALERT and not st["down_alerted"]:
                try:
                    ntfy(env, "tq-down", "Chores: TidyQuest not answering", "Ticks wait in TidyQuest. Nothing is lost. %s" % err, None, 4, "warning")
                    st["down_alerted"] = True
                except (OSError, urllib.error.URLError):
                    pass
            save_state(st)
            return ["TidyQuest error: %s" % err]
        if st["down_alerted"]:
            try:
                ntfy(env, "tq-down", "Chores: TidyQuest is back", "Chores are flowing again.", None, 2, "white_check_mark")
            except (OSError, urllib.error.URLError):
                pass
        st["down_since"], st["down_alerted"] = None, False
        if not strict and not st.get("strict_alerted"):          # kid ticks would pay coins at once, with no check and no FUN
            try:
                ntfy(env, "tq-strict", "Chores: strict mode is off in TidyQuest",
                     "Ticks are not checked and earn no FUN. Turn strict mode on: TidyQuest, Settings.", None, 4, "warning")
                st["strict_alerted"] = True
            except (OSError, urllib.error.URLError):
                pass
        elif strict:
            st["strict_alerted"] = False
        pend_ids = {p["id"] for p in pend}
        for cid in sorted(int(c) for c in st["pending"]):
            if cid in pend_ids:
                continue
            it = st["pending"][str(cid)]
            settle(env, st, cid, it, cid in hist, hist.get(cid, {}))
            log.append("%s %d %s (%s)" % ("approved" if cid in hist else "rejected", cid, it["task"], it["kid"]))
        new = []
        for p in pend:
            kid = kid_of(p.get("displayName"))
            if kid and str(p["id"]) not in st["pending"] and p["id"] not in st["done"]:
                new.append({"id": p["id"], "kid": kid, "name": p["displayName"], "task": p["taskName"], "room": p["roomName"],
                            "coins": p["coinsEarned"], "at": p["completedAt"], "mode": p.get("assignmentMode")})
        before = len(st["pending"])
        announce(env, st, new, now)
        log += ["announced %d" % (len(st["pending"]) - before)] if len(st["pending"]) > before else []
        save_state(st)
    return log


def act(tq, env, action, ids):
    """`tq approve|reject IDS` from the phone. Returns the reply text."""
    with locked():
        st = load_state()
        try:
            pend = {p["id"]: p for p in tq.get("/api/completions/pending")["pending"]}
        except (RuntimeError, OSError) as err:
            return "Not done: TidyQuest not answering (%s)" % err
    out = []
    for cid in ids:
        p = pend.get(cid)
        if not p:
            out.append("%d: already handled" % cid)
            continue
        if action == "approve":
            code, _ = tq.call("POST", "/api/completions/%d/approve" % cid, {})
        else:
            code, _ = tq.call("DELETE", "/api/completions/%d/reject" % cid)
        out.append("%s %s (%s)" % ("approved" if action == "approve" and code == 200 else "rejected" if code == 200 else "FAILED %s" % code,
                                   p["taskName"], p["displayName"]))
    poll(tq, env)                                             # award and notices now, not in 20 s
    return "Done: " + "; ".join(out)


def make():
    return TQ(read_env(TQ_ENV)), read_env(NTFY_ENV)


def main(argv):
    cmd = argv[0] if argv else "poll"
    tq, env = make()
    if cmd == "status":
        st = load_state()
        pend = tq.get("/api/completions/pending")["pending"]
        print("pending in TidyQuest: %s" % [(p["id"], p["displayName"], p["taskName"]) for p in pend])
        print("tracked: %s" % {k: v["task"] for k, v in st["pending"].items()})
        return 0
    if cmd == "poll":
        for line in poll(tq, env) or ["nothing new"]:
            print(line)
        return 0
    if cmd == "run":
        while True:
            try:
                poll(tq, env)
            except Exception as err:  # noqa: BLE001 (the loop must live)
                print("poll error: %s" % err, file=sys.stderr, flush=True)
            time.sleep(POLL)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
