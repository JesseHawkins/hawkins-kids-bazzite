#!/usr/bin/env bash
# Install or remove the homelab timers (user units, no root). Usage: install|remove
#   kidpc-schedule: daily 00:10, applies the screen-time schedule to the PCs (timekpr.yml).
#   kidpc-webgames: every minute, blocks web game sites in AdGuard outside the game window.
#   kidpc-infractions: every 2 minutes, posts blocked-site attempts to ntfy topic kidpcs (#86).
#   kidpc-usage-snapshot: 20:10 and 23:50, saves each kid's day to local/usage/ (#89).
set -euo pipefail
D="$HOME/.config/systemd/user"; S="$(cd "$(dirname "$0")" && pwd)/systemd"
UNITS=(kidpc-schedule kidpc-webgames kidpc-infractions kidpc-usage-snapshot kidpc-credits)
case "${1:-}" in
  install) mkdir -p "$D"
           for u in "${UNITS[@]}"; do cp "$S/$u".{service,timer} "$D"/; done
           systemctl --user daemon-reload
           for u in "${UNITS[@]}"; do systemctl --user enable --now "$u.timer"; done
           systemctl --user list-timers "${UNITS[@]/%/.timer}" --no-pager ;;
  remove)  for u in "${UNITS[@]}"; do systemctl --user disable --now "$u.timer" || true; rm -f "$D/$u".{service,timer}; done
           systemctl --user daemon-reload ;;
  *) echo "usage: $0 install|remove"; exit 2 ;;
esac
