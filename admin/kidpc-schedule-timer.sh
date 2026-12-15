#!/usr/bin/env bash
# Install or remove the homelab timers (user units, no root). Usage: install|remove
#   kidpc-schedule: daily 00:10, applies the screen-time schedule to the PCs (timekpr.yml).
#   kidpc-webgames: every minute, blocks web game sites in AdGuard outside the game window.
#   kidpc-infractions: every 2 minutes, posts blocked-site attempts to ntfy topic kidpcs (#86).
#   kidpc-usage-snapshot: 20:10 and 23:50, saves each kid's day to local/usage/ (#89).
#   kidpc-credits: every 5 minutes, pushes awards, days and sales to the PCs (#93).
#   kidpc-wall: every 5 minutes, renders the wall display picture into local/wall/ (#101).
#   kidpc-weekly: 23:55 copies the day files from the PCs; Sundays 18:00 sends the weekly report (#100).
#   kidpc-ctl (service, no timer): parent commands from the phone, ntfy topic kidpcs-ctl (#96).
set -euo pipefail
D="$HOME/.config/systemd/user"; S="$(cd "$(dirname "$0")" && pwd)/systemd"
UNITS=(kidpc-schedule kidpc-webgames kidpc-infractions kidpc-usage-snapshot kidpc-credits kidpc-wall kidpc-weekly)
SERVICES=(kidpc-ctl)
case "${1:-}" in
  install) mkdir -p "$D"
           for u in "${UNITS[@]}"; do cp "$S/$u".{service,timer} "$D"/; done
           for u in "${SERVICES[@]}"; do cp "$S/$u.service" "$D"/; done
           systemctl --user daemon-reload
           for u in "${UNITS[@]}"; do systemctl --user enable --now "$u.timer"; done
           for u in "${SERVICES[@]}"; do systemctl --user enable "$u.service"; systemctl --user restart "$u.service"; done
           systemctl --user list-timers "${UNITS[@]/%/.timer}" --no-pager
           systemctl --user is-active "${SERVICES[@]/%/.service}" ;;
  remove)  for u in "${UNITS[@]}"; do systemctl --user disable --now "$u.timer" || true; rm -f "$D/$u".{service,timer}; done
           for u in "${SERVICES[@]}"; do systemctl --user disable --now "$u.service" || true; rm -f "$D/$u.service"; done
           systemctl --user daemon-reload ;;
  *) echo "usage: $0 install|remove"; exit 2 ;;
esac
