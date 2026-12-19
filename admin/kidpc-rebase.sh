#!/usr/bin/env bash
# kidpc-rebase.sh
# Rebase kid PCs to the custom image, reboot as needed, verify the signed image is booted.
# Runs all PCs in parallel. Safe to re-run: it picks up wherever each PC is.
#
# Usage:
#   ./kidpc-rebase.sh                  all PCs
#   ./kidpc-rebase.sh kidpc-juno       one PC (or several, space separated)
#
# Path per PC:
#   stock Bazzite  -> rebase unverified -> reboot
#   unverified     -> rebase signed     -> reboot
#   signed booted  -> PASS
set -uo pipefail

### ================= EDIT THESE =================
ADMIN_USER="jesse"
SUDO_PW=""                       # leave empty to be prompted once
IMAGE="ghcr.io/jessehawkins/hawkins-kids-bazzite:latest"
ALL_PCS=(kidpc-leo kidpc-ruby kidpc-juno)
BOOT_TIMEOUT="${BOOT_TIMEOUT:-600}"   # seconds to wait for a PC to come back
REBOOT_GRACE="${REBOOT_GRACE:-20}"    # seconds before polling after reboot
POLL="${POLL:-5}"                     # seconds between polls
### ==============================================

UNVERIFIED="ostree-unverified-registry:$IMAGE"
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

# remote command as admin
r()  { local h=$1; shift; ssh "${SSH_OPTS[@]}" "$ADMIN_USER@$h" "$@"; }
# remote command as root (fresh sudo read so the password never lands anywhere else)
rs() { local h=$1; shift; printf '%s\n' "$SUDO_PW" | r "$h" "sudo -k -S -p '' $*"; }

# prints "booted_ref|staged_ref"
state() {
  r "$1" "rpm-ostree status --json" 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)["deployments"]
except Exception:
    sys.exit(1)
ref = lambda x: x.get("container-image-reference", "") or ""
b = [ref(x) for x in d if x.get("booted")]
s = [ref(x) for x in d if x.get("staged")]
print((b or [""])[0] + "|" + (s or [""])[0])'
}

boot_id() { r "$1" "cat /proc/sys/kernel/random/boot_id" 2>/dev/null; }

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

do_rebase() {
  local h=$1 target=$2
  if rs "$h" "rpm-ostree rebase $target" >>"$WORK/$h.log" 2>&1; then
    return 0
  fi
  log "$h" "Rebase output (last 15 lines):"
  tail -n 15 "$WORK/$h.log" | sed "s/^/              /"
  return 1
}

process_host() {
  local h=$1 st booted staged
  if ! r "$h" true 2>/dev/null; then
    result "$h" FAIL "SSH unreachable (name/IP, power, or ssh-copy-id)"
    return
  fi
  if ! rs "$h" true >/dev/null 2>&1; then
    result "$h" FAIL "sudo password rejected"
    return
  fi

  for _ in 1 2 3 4; do  # at most 4 rounds of rebase and reboot
    if ! st="$(state "$h")" || [ -z "$st" ]; then
      result "$h" FAIL "could not read rpm-ostree status"
      return
    fi
    booted="${st%%|*}"
    staged="${st#*|}"
    log "$h" "Booted: ${booted:-unknown}"
    [ -n "$staged" ] && log "$h" "Staged: $staged"

    if [ "$booted" = "$SIGNED" ]; then
      result "$h" PASS "booted signed image"
      return
    fi

    if [ "$staged" = "$SIGNED" ] || [ "$staged" = "$UNVERIFIED" ]; then
      log "$h" "Target already staged, reboot only"
    elif [ "$booted" = "$UNVERIFIED" ]; then
      log "$h" "Step 2/2: rebase to signed image"
      do_rebase "$h" "$SIGNED" || { result "$h" FAIL "signed rebase failed"; return; }
    else
      log "$h" "Step 1/2: rebase to unverified image (download, several minutes)"
      do_rebase "$h" "$UNVERIFIED" || { result "$h" FAIL "unverified rebase failed"; return; }
    fi

    if ! reboot_and_wait "$h"; then
      result "$h" FAIL "did not come back within ${BOOT_TIMEOUT}s"
      return
    fi
  done
  result "$h" FAIL "did not reach signed image after 4 passes"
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
exit $rc
