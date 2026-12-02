#!/usr/bin/env bash
# Remove Konsole from the default taskbar pins and start menu Favorites
# that Bazzite gives new user profiles. Fails the build if any remain.
set -euo pipefail
LAYOUT=/usr/share/plasma/layout-templates/org.kde.plasma.desktop.defaultPanel/contents/layout.js
PINS=/usr/share/plasma/shells/org.kde.plasma.desktop/contents/updates/bazzite-pins.js
FAVS=/usr/share/kde-settings/kde-profile/default/xdg/kicker-extra-favoritesrc

for f in "$LAYOUT" "$PINS" "$FAVS"; do
  [ -f "$f" ] || echo "WARN: $f not found (upstream changed?)"
done
[ -f "$LAYOUT" ] && sed -i '/"applications:org\.kde\.konsole\.desktop",\?[[:space:]]*$/d' "$LAYOUT"
[ -f "$PINS" ]   && sed -i '/"applications:org\.kde\.konsole\.desktop",\?[[:space:]]*$/d' "$PINS"
[ -f "$FAVS" ]   && sed -i 's/org\.kde\.konsole\.desktop;//g' "$FAVS"

left=$(grep -l -i konsole "$LAYOUT" "$PINS" "$FAVS" 2>/dev/null || true)
if [ -n "$left" ]; then
  echo "ERROR: konsole still pinned in: $left"
  exit 1
fi
echo "Konsole removed from default pins."
