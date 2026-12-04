#!/usr/bin/env bash
# Install or remove the daily schedule timer on homelab (user units, no root). Usage: install|remove
set -euo pipefail
D="$HOME/.config/systemd/user"; S="$(cd "$(dirname "$0")" && pwd)/systemd"
case "${1:-}" in
  install) mkdir -p "$D"; cp "$S"/kidpc-schedule.{service,timer} "$D"/
           systemctl --user daemon-reload; systemctl --user enable --now kidpc-schedule.timer
           systemctl --user list-timers kidpc-schedule.timer --no-pager ;;
  remove)  systemctl --user disable --now kidpc-schedule.timer; rm -f "$D"/kidpc-schedule.{service,timer}
           systemctl --user daemon-reload ;;
  *) echo "usage: $0 install|remove"; exit 2 ;;
esac
