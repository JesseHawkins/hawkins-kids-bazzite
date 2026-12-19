#!/usr/bin/env bash
# Offline test of timekpr.yml against tests/timekpra-mock (no PCs touched).
# Mock reproduces kidpc-leo's 0.5.11 output, including --userinfo showing
# PLAYTIME_* booleans as False while the saved file has the real values.
# Usage: bash ansible/tests/run.sh   (from anywhere)
set -euo pipefail
cd "$(dirname "$0")/.."
# House time: the PCs, homelab and the data files (school calendars, test windows) all use it.
# CI runners are on UTC; without this, naive times in the tests shift by 8 hours.
export TZ=America/Los_Angeles
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export TK_STATE=$T/state.json TK_DIR=$T/cfg ANSIBLE_BECOME_ASK_PASS=False HAWKINS_CALENDARS=$PWD/calendars.example
mkdir -p "$TK_DIR"
H="0;1;2;3;4;5;6;7;8;9;10;11;12;13;14;15;16;17;18;19;20;21;22;23"
python3 - "$H" "$TK_STATE" <<'PY'
import json, sys
H, st = sys.argv[1], sys.argv[2]
d = {f"ALLOWED_HOURS_{i}": H for i in range(1, 8)}
d.update({"ALLOWED_WEEKDAYS": "1;2;3;4;5;6;7", "LIMITS_PER_WEEKDAYS": ";".join(["86400"] * 7),
          "TRACK_INACTIVE": "False", "HIDE_TRAY_ICON": "False", "LOCKOUT_TYPE": "terminate",
          "PLAYTIME_ENABLED": "False", "PLAYTIME_LIMIT_OVERRIDE_ENABLED": "False",
          "PLAYTIME_UNACCOUNTED_INTERVALS_ENABLED": "True", "PLAYTIME_ALLOWED_WEEKDAYS": "1;2;3;4;5;6;7",
          "PLAYTIME_LIMITS_PER_WEEKDAYS": "0;0;0;0;0;0;0", "PLAYTIME_ACTIVITIES": "", "TIME_LEFT_DAY": "33571"})
json.dump(d, open(st, "w"))
PY
"$PWD/tests/timekpra-mock" --setlockouttype leo terminate   # writes the saved file
"$PWD/tests/timekpra-mock" --setlockouttype guest terminate
: > "$TK_STATE.log"
printf '[SESSION]\nTIMEKPR_USERS_EXCL = testtimekpr;gdm;gdm3;kdm;lightdm;mdm;lxdm;xdm;sddm;cdm\n[PLAYTIME]\nTIMEKPR_PLAYTIME_ENABLED = False\nTIMEKPR_PLAYTIME_ENHANCED_ACTIVITY_MONITOR_ENABLED = False\n' > "$T/timekpr.conf"
printf '[kidpcs]\nlocalhost ansible_connection=local kid=leo ansible_python_interpreter=%s\n' "$(command -v python3)" > "$T/inv.ini"
X=(-i "$T/inv.ini" -e @group_vars/kidpcs.yml -e ansible_become=false -e timekpra_bin="$PWD/tests/timekpra-mock"
   -e screentime_bin="$T/bin/hawkins-screentime" -e screentime_conf="$T/etc/screentime.json" -e screentime_unit_dir="$T/units" -e screentime_manage_systemd=false -e screentime_owner="$(id -un)"
   -e timekpr_conf="$T/timekpr.conf" -e timekpr_user_dir="$TK_DIR" -e timekpr_manage_service=false -e kid_quiet_manage=false)
recap() { grep -E '^localhost +:' | sed 's/  */ /g'; }
fail() { echo "FAIL: $*"; exit 1; }

ansible-playbook timekpr.yml "${X[@]}" --syntax-check >/dev/null || fail "syntax"
out=$(ansible-playbook timekpr.yml "${X[@]}" --check 2>&1); grep -q 'failed=0' <<<"$out" || fail "check mode: $out"
[ -s "$TK_STATE.log" ] && grep -qv -- '--userinfo' "$TK_STATE.log" && fail "check mode sent set commands"
r1=$(ansible-playbook timekpr.yml "${X[@]}" 2>&1 | recap); echo "run 1: $r1"; [[ $r1 == *"failed=0"* ]] || fail "run 1"
r2=$(ansible-playbook timekpr.yml "${X[@]}" 2>&1 | recap); echo "run 2: $r2"; [[ $r2 == *"changed=0"* && $r2 == *"failed=0"* ]] || fail "run 2 not idempotent"
grep -q '^TIMEKPR_USERS_EXCL = .*;jesse$' "$T/timekpr.conf" || fail "jesse not excluded"
python3 -I tests/test_school_calendar.py
python3 -I tests/test_screentime.py
python3 -I tests/test_webgames_dns.py
python3 -I tests/test_guard.py >/dev/null
python3 -I tests/test_infractions.py
python3 -I tests/test_usage_snapshot.py
python3 -I tests/test_credits.py
python3 -I tests/test_credits_admin.py >/dev/null
python3 -I tests/test_ctl.py >/dev/null
python3 -I tests/test_tidyquest.py >/dev/null
python3 -I tests/test_mytime.py
python3 -I tests/test_wall.py
python3 -I tests/test_weekly.py
python3 -I tests/test_dummy_display.py
python3 -I tests/test_task_args.py
python3 -I tests/test_bootloader_pending.py
python3 -I tests/test_evidence.py
test -s "$T/etc/screentime.json" || fail "screentime.json not written"
echo "PASS"
