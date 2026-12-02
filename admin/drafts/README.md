# Drafts (not in the image)

Tested offline Dec 1 2026, never run on a PC. Parked until the start menu and
taskbar layout is finalized. See the plan doc, Section 2, "Notes: terminal pins".

- `unpin-terminal-defaults.sh`: build-time script. Removes Konsole from the
  default taskbar (`layout.js`, `bazzite-pins.js`) and start menu Favorites
  (`kicker-extra-favoritesrc`). Fails the build if Konsole remains.
  Would go in `files/scripts/` with a `script` module in the recipe.
- `unpin-terminal.py`: per-user cleanup. Removes terminal pins from
  `plasma-org.kde.plasma.desktop-appletsrc` (`launchers=`),
  `kactivitymanagerd-statsrc` (`ordering=`) and the activity database
  (`targettedResource` rows). Skips wheel. Must run before plasmashell and
  kactivitymanagerd start (planned hook: `/etc/xdg/plasma-workspace/env/`,
  unverified on Plasma 6). Logs to the journal, tag `hawkins-unpin`.
