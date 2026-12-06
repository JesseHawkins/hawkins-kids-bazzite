#!/usr/bin/env bash
# Today's use on the kid PCs: PC time, game time, and each Steam game session.
# Run from homelab:  bash admin/kidpc-usage.sh [kidpc-leo kidpc-ruby ...]
# Reads Timekpr's work files and Steam's compat_log. Read only.
set -u
hosts=("$@")
[ ${#hosts[@]} -eq 0 ] && hosts=(kidpc-leo kidpc-ruby kidpc-juno)

read -r -d '' remote <<'PY'
import glob, os, re, socket, subprocess, datetime

def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout

kids = [re.search(r"timekpr\.(.*)\.conf", p).group(1) for p in glob.glob("/var/lib/timekpr/config/timekpr.*.conf")]
kid = [k for k in kids if k not in ("jesse", "guest", "USER")][0]
now = datetime.datetime.now()
today = now.strftime("%F")

def hm(sec):
    return "%dh %02dm" % (sec // 3600, sec % 3600 // 60)

work = sh("sudo -n cat /var/lib/timekpr/work/%s.time" % kid)
val = lambda k: int(re.search(r"^%s = (\d+)" % k, work, re.M).group(1))
print("== %s (%s) %s" % (socket.gethostname(), kid, now.strftime("%a %F %R")))
print("  PC time today:   " + hm(val("TIME_SPENT_DAY")))

steam = "/var/home/%s/.local/share/Steam" % kid
tools = {"4183110", "1493710", "1391110", "1070560", "4000000"}
def name(app):
    out = sh("sudo -n grep -m1 '\"name\"' %s/steamapps/appmanifest_%s.acf" % (steam, app))
    m = re.search(r'"name"\s+"(.*)"', out)
    return m.group(1) if m else "app " + app

start, rows = {}, []
for line in sh("sudo -n cat %s/logs/compat_log.txt" % steam).splitlines():
    if not line.startswith("[" + today):
        continue
    t = line[12:17]
    m = re.search(r"StartSession: appID (\d+) session", line)
    if m and "secondary" not in line and m.group(1) not in tools:
        start.setdefault(m.group(1), t)
    m = re.search(r"release session\(s\) for appID (\d+)", line)
    if m and m.group(1) in start:
        rows.append((start.pop(m.group(1)), t, m.group(1)))
# A session with no release line is running only if its process is alive; otherwise its end is unknown.
running = sh("ps -u %s -o args --no-headers" % kid)
for a, t in start.items():
    rows.append((t, "now" if ("SteamLaunch AppId=%s " % a) in running else "?", a))
# Timekpr's PLAYTIME_SPENT is not true play time: the window script sets time left, which rewrites it.
def mins(t):
    return int(t[:2]) * 60 + int(t[3:5])
spans = sorted((mins(a), mins(now.strftime("%H:%M") if b == "now" else b)) for a, b, _ in rows if b != "?")
total, end = 0, 0
for a, b in spans:
    a = max(a, end)
    if b > a:
        total += b - a
        end = b
print("  Steam game time: %s (sessions merged; Minecraft and Lutris not included)" % hm(total * 60))
print("  Steam sessions today:")
for a, b, app in sorted(rows):
    print("    %-26s %s to %s%s" % (name(app), a, b, "  (end not logged, not counted)" if b == "?" else ""))
if not rows:
    print("    none")
PY

for h in "${hosts[@]}"; do
  ssh -o BatchMode=yes -o ConnectTimeout=8 "jesse@$h" python3 - <<<"$remote" 2>&1 || echo "== $h: unreachable"
done
