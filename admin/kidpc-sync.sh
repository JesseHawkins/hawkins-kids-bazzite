#!/usr/bin/env bash
# kidpc-sync.sh
# Bring the kid PCs in lockstep with the latest build of the custom image.
# For each PC, in parallel:
#   1. Confirm it is booted on the signed custom image.
#   2. Pull the latest image (rpm-ostree upgrade). Stages it if newer.
#   3. If something is staged: reboot, wait, confirm the new version booted.
#   4. If nothing is staged: report up to date. No reboot.
# Safe to re-run any time.
#
# Usage:
#   ./kidpc-sync.sh                  all PCs
#   ./kidpc-sync.sh kidpc-juno       one PC (or several, space separated)
set -uo pipefail

### ================= EDIT THESE =================
ADMIN_USER="jesse"
SUDO_PW=""                       # leave empty to be prompted once
IMAGE="ghcr.io/jessehawkins/hawkins-kids-bazzite:latest"
ALL_PCS=(kidpc-leo kidpc-ruby kidpc-juno)
BOOT_TIMEOUT="${BOOT_TIMEOUT:-600}"   # seconds to wait for a PC to come back
REBOOT_GRACE="${REBOOT_GRACE:-20}"    # seconds before polling after reboot
POLL="${POLL:-5}"                     # seconds between polls
BUSY_RETRIES="${BUSY_RETRIES:-20}"    # waits while another update is running
BUSY_WAIT="${BUSY_WAIT:-30}"          # seconds per wait
### ==============================================

SIGNED="ostree-image-signed:docker://$IMAGE"
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=5 -o ServerAliveInterval=15
          -o ServerAliveCountMax=4 -o StrictHostKeyChecking=accept-new -o LogLevel=ERROR)

PCS=("$@")
[ ${#PCS[@]} -eq 0 ] && PCS=("${ALL_PCS[@]}")

if [ -z "$SUDO_PW" ]; then
  read -rsp "sudo password for $ADMIN_USER: " SUDO_PW
  echo
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

log()    { printf '%s [%-10s] %s\n' "$(date +%H:%M:%S)" "$1" "$2"; }
result() { printf '%-4s  %s: %s\n' "$2" "$1" "$3" > "$WORK/$1.result"; log "$1" "$2: $3"; }

r()  { local h=$1; shift; ssh "${SSH_OPTS[@]}" "$ADMIN_USER@$h" "$@"; }
rs() { local h=$1; shift; printf '%s\n' "$SUDO_PW" | r "$h" "sudo -k -S -p '' $*"; }

# prints: booted_ref|booted_checksum|booted_version|staged_checksum|staged_version
state() {
  r "$1" "rpm-ostree status --json" 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)["deployments"]
except Exception:
    sys.exit(1)
g = lambda x, k: str(x.get(k, "") or "")
b = next((x for x in d if x.get("booted")), {})
s = next((x for x in d if x.get("staged")), {})
print("|".join([g(b, "container-image-reference"), g(b, "checksum"), g(b, "version"),
                g(s, "checksum"), g(s, "version")]))'
}

boot_id() { r "$1" "cat /proc/sys/kernel/random/boot_id" 2>/dev/null; }
short()   { printf '%s' "${1:0:12}"; }

reboot_and_wait() {
  local h=$1 old new waited=0
  old="$(boot_id "$h")"
  log "$h" "Rebooting"
  rs "$h" "systemd-run --on-active=3 systemctl reboot" >>"$WORK/$h.log" 2>&1
  sleep "$REBOOT_GRACE"
  while [ "$waited" -lt "$BOOT_TIMEOUT" ]; do
    new="$(boot_id "$h")"
    if [ -n "$new" ] && [ "$new" != "$old" ]; then
      log "$h" "Back up (~$((waited + REBOOT_GRACE))s)"
      return 0
    fi
    sleep "$POLL"
    waited=$((waited + POLL))
  done
  return 1
}

# rpm-ostree upgrade, waiting if Bazzite's own updater is mid-transaction
do_upgrade() {
  local h=$1 i out
  for ((i = 1; i <= BUSY_RETRIES; i++)); do
    out="$(rs "$h" "rpm-ostree upgrade" 2>&1)"
    rc=$?
    printf '%s\n' "$out" >>"$WORK/$h.log"
    if [ $rc -eq 0 ]; then return 0; fi
    if grep -qi 'transaction in progress' <<<"$out"; then
      log "$h" "Another update is running, waiting ${BUSY_WAIT}s ($i/$BUSY_RETRIES)"
      sleep "$BUSY_WAIT"
      continue
    fi
    log "$h" "Upgrade output (last 15 lines):"
    tail -n 15 "$WORK/$h.log" | sed "s/^/              /"
    return 1
  done
  return 1
}

process_host() {
  local h=$1 st bref bsum bver ssum sver
  if ! r "$h" true 2>/dev/null; then
    result "$h" FAIL "SSH unreachable (name/IP, power, or key)"
    return
  fi
  if ! rs "$h" true >/dev/null 2>&1; then
    result "$h" FAIL "sudo password rejected"
    return
  fi

  if ! st="$(state "$h")" || [ -z "$st" ]; then
    result "$h" FAIL "could not read rpm-ostree status"
    return
  fi
  IFS='|' read -r bref bsum bver ssum sver <<<"$st"
  if [ "$bref" != "$SIGNED" ]; then
    result "$h" FAIL "not on the signed custom image ($bref). Run kidpc-rebase.sh first"
    return
  fi
  log "$h" "Booted: ${bver:-?} ($(short "$bsum"))"

  log "$h" "Checking for a newer image"
  do_upgrade "$h" || { result "$h" FAIL "rpm-ostree upgrade failed"; return; }

  IFS='|' read -r bref bsum bver ssum sver <<<"$(state "$h")"
  if [ -z "$ssum" ] || [ "$ssum" = "$bsum" ]; then
    result "$h" PASS "up to date, ${bver:-?} ($(short "$bsum")), no reboot needed"
    return
  fi

  log "$h" "Staged: ${sver:-?} ($(short "$ssum"))"
  local want="$ssum"
  reboot_and_wait "$h" || { result "$h" FAIL "did not come back within ${BOOT_TIMEOUT}s"; return; }

  IFS='|' read -r bref bsum bver ssum sver <<<"$(state "$h")"
  if [ "$bsum" = "$want" ] && [ "$bref" = "$SIGNED" ]; then
    result "$h" PASS "updated and rebooted, now ${bver:-?} ($(short "$bsum"))"
  else
    result "$h" FAIL "rebooted but booted $(short "$bsum"), expected $(short "$want")"
  fi
}

log "all" "Image: $IMAGE"
log "all" "PCs:   ${PCS[*]}"
for h in "${PCS[@]}"; do
  : >"$WORK/$h.log"
  process_host "$h" &
done
wait

echo
echo "================ SUMMARY ================"
rc=0
for h in "${PCS[@]}"; do
  if [ -f "$WORK/$h.result" ]; then cat "$WORK/$h.result"; else echo "FAIL  $h: no result"; fi
  grep -q '^PASS' "$WORK/$h.result" 2>/dev/null || rc=1
done
[ $rc -eq 0 ] && echo "All PCs in lockstep with the latest image."
exit $rc
