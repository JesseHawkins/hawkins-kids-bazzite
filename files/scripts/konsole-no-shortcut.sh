#!/usr/bin/env bash
# Konsole gets no default global shortcut (Ctrl+Alt+T) in this image (#155, Dec 18).
# Kids must not open a terminal. Hiding Konsole from their menu and search was not enough: KDE's shortcut
# service registers Ctrl+Alt+T at every login from these desktop files (kglobalacceld 6.8.4,
# GlobalShortcutsRegistry::loadSettings and detectAppsWithShortcuts), whatever a user file says.
# Konsole stays installed; an admin can set a shortcut in System Settings.
set -euo pipefail
for f in /usr/share/applications/org.kde.konsole.desktop /usr/share/kglobalaccel/org.kde.konsole.desktop; do
    [ -e "$f" ] || continue
    sed -i --follow-symlinks '/^X-KDE-Shortcuts=/d' "$f"
    if grep -q '^X-KDE-Shortcuts=' "$f"; then echo "still has a shortcut: $f" >&2; exit 1; fi
done
