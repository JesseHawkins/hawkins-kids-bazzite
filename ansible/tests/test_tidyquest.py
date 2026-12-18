"""Offline test of admin/kidpc-tidyquest.py (#167) against a mock TidyQuest and a mock ntfy.
Run: python3 -I ansible/tests/test_tidyquest.py"""
import importlib.util
import json
import os
import pathlib
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[2]
tmp = tempfile.mkdtemp()
os.environ["KIDPC_CREDITS_DATA"] = os.path.join(tmp, "parents.json")
os.environ["KIDPC_TQ_STATE"] = os.path.join(tmp, "tq-state.json")
os.environ["KIDPC_CTL_STATE"] = os.path.join(tmp, "ctl-state.json")
os.environ["KIDPC_CREDITS_DATA"] = os.path.join(tmp, "parents.json")
os.environ["HAWKINS_CALENDARS"] = str(ROOT / "ansible/calendars.example")


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "admin" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tq = load("tq", "kidpc-tidyquest.py")
tq.kc.push = lambda d=None, quiet=False: 0
tq.kc.apply_schedule_now = lambda: None

# ---- mock TidyQuest ----
TQS = {"pending": {}, "hist": [], "strict": True, "down": False, "logins": 0, "next": 100}


def tick(kid, task, room, coins, mode="first"):
    cid = TQS["next"]
    TQS["next"] += 1
    TQS["pending"][cid] = {"id": cid, "taskId": cid, "userId": 1, "completedAt": "2026-12-18T22:15:00.000Z", "coinsEarned": coins,
                           "taskName": task, "roomName": room, "assignmentMode": mode, "displayName": kid.capitalize()}
    return cid


class TQH(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_any(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        path = self.path.split("?")[0]
        if path == "/api/auth/login":
            TQS["logins"] += 1
            return self.reply(200, {"token": "t0k"})
        if TQS["down"]:
            return self.reply(502, None)
        if self.headers.get("Authorization") != "Bearer t0k":
            return self.reply(401, {"error": "x"})
        if path == "/api/completions/pending":
            return self.reply(200, {"pending": list(TQS["pending"].values())})
        if path == "/api/history":
            return self.reply(200, {"history": TQS["hist"]})
        if path == "/api/users/strict-mode-config":
            return self.reply(200, {"strictMode": TQS["strict"]})
        parts = path.split("/")
        if len(parts) == 5 and parts[2] == "completions":
            cid = int(parts[3])
            if cid not in TQS["pending"]:
                return self.reply(409, {"error": "completion_not_pending"})
            p = TQS["pending"].pop(cid)
            if parts[4] == "approve":
                TQS["hist"].insert(0, {"id": cid, "coinsEarned": p["coinsEarned"], "taskName": p["taskName"]})
            return self.reply(200, {"success": True})
        self.reply(404, None)

    do_GET = do_POST = do_DELETE = do_any


NT = []     # (path, headers, body)
NTDOWN = [False]


class NH(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode()
        code = 503 if NTDOWN[0] else 200
        if code == 200:
            NT.append((self.path, dict(self.headers), body))
        self.send_response(code)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


def serve(handler):
    srv = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


a, b = serve(TQH), serve(NH)
client = tq.TQ({"TQ_URL": "http://127.0.0.1:%d" % a.server_port, "TQ_USER": "bridge", "TQ_PASS": "pw"})
env = {"NTFY_URL": "http://127.0.0.1:%d" % b.server_port, "NTFY_TOPIC": "kidpcs", "NTFY_CTL_TOPIC": "kidpcs-ctl",
       "NTFY_CTL_TOKEN": "wr", "NTFY_BUTTON_TOKEN": "btn"}


def parents():
    try:
        return json.load(open(os.environ["KIDPC_CREDITS_DATA"]))
    except OSError:
        return {}


# 1. One tick: a message in words, two buttons, no ids in the title.
c1 = tick("juno", "Put away backpack", "Bedroom - Kids", 5)
tq.poll(client, env)
assert len(NT) == 1, NT
path, hd, body = NT[0]
assert path == "/kidpcs/tq-%d" % c1, path
assert hd["Title"] == "Juno did: Put away backpack", hd["Title"]
assert body.startswith("Bedroom - Kids, worth 5 FUN min"), body
assert str(c1) not in hd["Title"] + body
acts = hd["Actions"].split("; ")
assert len(acts) == 2 and "Approve +5" in acts[0] and "body=tq approve %d" % c1 in acts[0] and "body=tq reject %d" % c1 in acts[1], acts
assert hd["Authorization"] == "Bearer wr" and "kidpcs-ctl" in acts[0] and "Bearer btn" in acts[0]
assert TQS["logins"] == 1, "one login, token kept"

# 2. A second poll does not repeat the message.
tq.poll(client, env)
assert len(NT) == 1

# 3. Approve from the phone: TidyQuest approves, FUN award exactly once, the message is replaced.
r = tq.act(client, env, "approve", [c1])
assert r == "Done: approved Put away backpack (Juno)", r
aw = parents()["awards"]
assert len(aw) == 1 and aw[0]["user"] == "juno" and aw[0]["seconds"] == 300 and aw[0]["id"] == "tq-%d-juno" % c1, aw
assert aw[0]["note"] == "Chore approved: Put away backpack." and aw[0]["by"] == "Mom and Dad", aw
assert NT[-1][0] == "/kidpcs/tq-%d" % c1 and NT[-1][1]["Title"].startswith("Approved: Juno did: Put away backpack (+5"), NT[-1]
assert "Actions" not in NT[-1][1]
tq.poll(client, env)
assert len(parents()["awards"]) == 1, "poll again: still one award"
assert tq.act(client, env, "approve", [c1]) == "Done: %d: already handled" % c1, "second tap"
assert len(parents()["awards"]) == 1

# 4. Reject: un-ticked in TidyQuest, a sticky notice for the kid, no award.
c2 = tick("juno", "Empty the dishwasher", "Kitchen", 15)
tq.poll(client, env)
assert tq.act(client, env, "reject", [c2]).startswith("Done: rejected Empty the dishwasher")
m = parents()["messages"]
assert len(m) == 1 and m[0]["user"] == "juno" and m[0]["sticky"] is True and "Empty the dishwasher" in m[0]["text"], m
assert len(parents()["awards"]) == 1
assert NT[-1][1]["Title"].startswith("Rejected: Juno did: Empty the dishwasher"), NT[-1]

# 5. A parent approves inside the TidyQuest app (no phone tap): the next poll awards.
c3 = tick("leo", "Feed the dog", "Pets", 10)
tq.poll(client, env)
p = TQS["pending"].pop(c3)
TQS["hist"].insert(0, {"id": c3, "coinsEarned": 10})
log = tq.poll(client, env)
assert any(l.startswith("approved") for l in log), log
assert [x["seconds"] for x in parents()["awards"] if x["user"] == "leo"] == [600]

# 6. TidyQuest down or erroring is NOT a rejection.
c4 = tick("ruby", "Water the plants", "Living Room", 5)
tq.poll(client, env)
n_msgs = len(parents().get("messages", []))
TQS["down"] = True
assert tq.poll(client, env)[0].startswith("TidyQuest error")
TQS["down"] = False
assert len(parents().get("messages", [])) == n_msgs and str(c4) in tq.load_state()["pending"], "still tracked"
tq.act(client, env, "approve", [c4])

# 7. ntfy down: the item is not marked sent, so the next poll sends it.
c5 = tick("ruby", "Make bed", "Bedroom - Kids", 5)
NTDOWN[0] = True
tq.poll(client, env)
assert str(c5) not in tq.load_state()["pending"]
NTDOWN[0] = False
before = len(NT)
tq.poll(client, env)
assert len(NT) == before + 1 and NT[-1][0] == "/kidpcs/tq-%d" % c5
tq.act(client, env, "approve", [c5])

# 8. 12 ticks at once: 10 single messages, the other 2 in one digest with Approve all / Reject all.
ids = [tick("leo", "Chore %d" % i, "Kitchen", 5) for i in range(12)]
before = len(NT)
tq.poll(client, env, now=__import__("time").time() + 1000)
sent = NT[before:]
singles = [s for s in sent if not s[0].startswith("/kidpcs/tq-d-")]
digests = [s for s in sent if s[0].startswith("/kidpcs/tq-d-")]
assert len(singles) == 10 and len(digests) == 1, (len(singles), len(digests))
d = digests[0]
assert d[1]["Title"] == "Leo ticked 2 more chores (+10 FUN min if all approved)", d[1]["Title"]
assert "- Chore 10 (+5)" in d[2] and "- Chore 11 (+5)" in d[2]
assert "Approve all 2" in d[1]["Actions"] and "body=tq approve %d %d" % (ids[10], ids[11]) in d[1]["Actions"], d[1]["Actions"]
r = tq.act(client, env, "approve", [ids[10], ids[11]])
assert r.count("approved") == 2, r
assert NT[-1][1]["Title"].startswith("Handled: Leo ticked 2 more chores"), NT[-1][1]["Title"]
assert sum(1 for x in parents()["awards"] if x["user"] == "leo") == 3
for i in ids[:10]:
    tq.act(client, env, "reject", [i])

# 9. Strict mode off: one warning to the parents.
TQS["strict"] = False
before = len(NT)
tq.poll(client, env)
tq.poll(client, env)
assert [n[0] for n in NT[before:]] == ["/kidpcs/tq-strict"], NT[before:]
TQS["strict"] = True
tq.poll(client, env)

# 10. Same award id twice is skipped; a zero-coin chore gives no award.
tq.kc.main(["award", "--id", "x1", "leo", "5", "a"])
tq.kc.main(["award", "--id", "x1", "leo", "5", "a"])
assert sum(1 for x in parents()["awards"] if x["id"] == "x1-leo") == 1
n = len(parents()["awards"])
c6 = tick("juno", "Smile", "Kitchen", 0)
tq.poll(client, env)
tq.act(client, env, "approve", [c6])
assert len(parents()["awards"]) == n

# 10b. The token is saved: a second client (a phone tap) logs in zero times; a rejected token logs in once, not in a loop.
logins = TQS["logins"]
c2 = tq.TQ({"TQ_URL": "http://127.0.0.1:%d" % a.server_port, "TQ_USER": "bridge", "TQ_PASS": "pw"})
assert c2.token == "t0k" and os.stat(tq.TOKEN).st_mode & 0o777 == 0o600
tq.poll(c2, env)
assert TQS["logins"] == logins, "reused the saved token"
c2.token = "stale"
tq.poll(c2, env)
assert TQS["logins"] == logins + 1 and c2.token == "t0k"
c2.token = "stale"
try:
    c2.call("GET", "/api/completions/pending")
    raise SystemExit("FAIL: relogin inside 60 s")
except RuntimeError as err:
    assert "throttled" in str(err)

# 11. kidpc-ctl parses the phone text and only digits get through.
ctl = load("ctl", "kidpc-ctl.py")
assert ctl.parse("tq approve 5") == ["tq", "approve", 5]
assert ctl.parse("TQ reject 5 6 7") == ["tq", "reject", 5, 6, 7]
for bad in ("tq approve", "tq approve x", "tq nuke 5", "tq approve 5; reboot", "tq approve " + " ".join(["1"] * 70)):
    try:
        ctl.parse(bad)
    except ValueError:
        continue
    raise SystemExit("FAIL: accepted %r" % bad)
print("ok: tidyquest bridge")
