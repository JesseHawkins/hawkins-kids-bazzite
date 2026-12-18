#!/usr/bin/env python3
"""Compare the three kid PCs side by side: what runs, what is configured, what a test left behind.

Usage: python3 admin/kidpc-state.py [pc ...]      (default: leo ruby juno)
Rows where the PCs differ are marked with '!'. Per-kid values have the kid's name replaced by KID.
Read only: runs status commands over ssh (sudo -n), changes nothing.
"""
import concurrent.futures
import subprocess
import sys

PROBE = r'''
K=$1; uid=$(id -u $K); B=unix:path=/run/user/$uid/bus
U() { sudo -n runuser -u $K -- env DBUS_SESSION_BUS_ADDRESS=$B XDG_RUNTIME_DIR=/run/user/$uid "$@" 2>/dev/null; }
h() { sudo -n sha256sum "$1" 2>/dev/null | cut -c1-10 || echo missing; }
echo "image=$(sudo -n bootc status --format=json 2>/dev/null | python3 -c 'import json,sys; s=json.load(sys.stdin)["status"]; b=s["booted"]["image"]; print(b["version"] if b else "?")')"
echo "staged=$(sudo -n bootc status --format=json 2>/dev/null | python3 -c 'import json,sys; s=json.load(sys.stdin)["status"]; st=s.get("staged"); print(st["image"]["version"] if st and st.get("image") else "-")')"
echo "booted_at=$(uptime -s)"
for f in /usr/local/libexec/hawkins-credits /usr/local/bin/hawkins-mytime /usr/local/libexec/hawkins/hawkins-pin-launcher \
         /usr/local/libexec/hawkins-screentime /usr/local/share/kwin/scripts/hawkins-osd-center/contents/code/main.js \
         /usr/local/libexec/hawkins/maintenance-reboot-ok; do echo "sha $(basename $f)=$(h $f)"; done
echo "credits mode=$(sudo -n python3 -c 'import json; c=json.load(open("/etc/hawkins/credits.json")); print(c["mode"], c["enforce_users"], "penalties" if c.get("penalties_enabled") else "no-penalties")')"
echo "credits rules=$(sudo -n python3 -c 'import json,hashlib; c=json.load(open("/etc/hawkins/credits.json")); print(hashlib.sha256(json.dumps([c["rules"], c["bank_max"], c["grace"], c["games"]], sort_keys=True).encode()).hexdigest()[:10])')"
echo "screentime.json=$(sudo -n sed "s/\\b$K\\b/KID/g" /etc/hawkins/screentime.json | sha256sum | cut -c1-10)"
C=/var/lib/timekpr/config/timekpr.$K.conf
echo "timekpr hours=$(sudo -n grep -E '^ALLOWED_HOURS_' $C | sha256sum | cut -c1-10)"
echo "timekpr hours today=$(sudo -n grep -E "^ALLOWED_HOURS_$(date +%u) " $C | cut -d= -f2 | tr -d ' ')"
echo "timekpr limits=$(sudo -n grep -E '^(LIMITS_PER_WEEKDAYS|PLAYTIME_LIMITS_PER_WEEKDAYS|PLAYTIME_ENABLED|PLAYTIME_LIMIT_ACTIVITIES) ' $C | sha256sum | cut -c1-10)"
echo "timekpr lockout=$(sudo -n grep -E '^LOCKOUT_TYPE' $C | cut -d= -f2 | tr -d ' ')"
for t in hawkins-credits.timer hawkins-screentime.timer uupd.timer hawkins-maintenance-reboot.timer; do
  echo "timer $t=$(systemctl is-active $t) next $(systemctl show $t -p NextElapseUSecRealtime --value | cut -c1-20)"; done
echo "transient units=$(systemctl list-units --no-legend --plain 'hawkins-restore*' 'hawkins-ydotoold*' 2>/dev/null | awk '{print $1}' | tr '\n' ' ')"
echo "ydotool socket=$(sudo -n test -S /run/hawkins-ydotool.sock && echo present || echo absent)"
echo "hold reboot=$(test -e /run/hawkins-hold-reboot && echo HELD || echo no)"
echo "root qa files=$(sudo -n sh -c 'ls -d /root/qa* 2>/dev/null' | tr '\n' ' ')"
s=$(loginctl list-sessions --no-legend | awk -v k=$K '$3==k && $4=="seat0" {print $1}')
echo "kid session=$( [ -n "$s" ] && loginctl show-session $s -p LockedHint --value | sed 's/yes/locked/;s/no/unlocked/' || echo none)"
echo "kid DND over fullscreen=$(U kreadconfig6 --file plasmanotifyrc --group DoNotDisturb --key WhenFullscreen)"
echo "kid osd-center script=$(U gdbus call --session -d org.kde.KWin -o /Scripting -m org.kde.kwin.Scripting.isScriptLoaded hawkins-osd-center | tr -d '(),')"
echo "kid timekpr client=$(pgrep -u $K -f timekpr/client/timekprc >/dev/null && echo RUNNING || echo off)"
echo "kid user units=$(U systemctl --user list-units --no-legend --plain 'qa-*' | awk '{print $1}' | tr '\n' ' ')"
echo "kid taskbar=$(sudo -n grep -h '^launchers=' /var/home/$K/.config/plasma-org.kde.plasma.desktop-appletsrc | head -1 | cut -d= -f2 | sha256sum | cut -c1-10)"
echo "kid playtime left=$(sudo -n timekpra --userinfo $K | awk -F': ' '/^PLAYTIME_LEFT_DAY/ {print $2}')"
'''


EXPECTED_DIFF = ("booted_at", "timer uupd.timer")      # uupd.timer has a random delay (RandomizedDelaySec)


def probe(pc):
    r = subprocess.run(["ssh", "-n", "-o", "ConnectTimeout=8", "jesse@kidpc-" + pc, "bash -s -- " + pc + " <<'EOF'\n" + PROBE + "\nEOF"],
                       capture_output=True, text=True, timeout=120)
    out = {}
    for line in r.stdout.splitlines():
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip().replace(pc, "KID")
    if r.returncode and not out:
        out["ssh"] = "FAILED rc=%d" % r.returncode
    return out


def main(argv):
    pcs = argv or ["leo", "ruby", "juno"]
    with concurrent.futures.ThreadPoolExecutor() as ex:
        res = dict(zip(pcs, ex.map(probe, pcs)))
    keys = []
    for pc in pcs:
        keys += [k for k in res[pc] if k not in keys]
    w = max(len(k) for k in keys) + 2
    cw = max(10, max(len(v) for r in res.values() for v in r.values()) + 2)
    cw = min(cw, 34)
    print("  " + "".ljust(w) + "".join(pc.ljust(cw) for pc in pcs))
    diff = 0
    for k in keys:
        vals = [res[pc].get(k, "?") for pc in pcs]
        mark = "! " if len(set(vals)) > 1 and k not in EXPECTED_DIFF else "  "
        diff += mark == "! "
        print(mark + k.ljust(w) + "".join(v[:cw - 2].ljust(cw) for v in vals))
    print("\n%d row(s) differ" % diff)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
