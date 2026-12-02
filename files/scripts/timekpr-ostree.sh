#!/usr/bin/env bash
# Make timekpr-next work on already-installed (ostree) PCs.
# Packages' /var content and %post-created groups only reach a PC on first
# install. Ship /var/lib/timekpr as a factory copy that tmpfiles restores at
# boot (usr/lib/tmpfiles.d/hawkins-timekpr.conf); the group comes from
# usr/lib/sysusers.d/hawkins-timekpr.conf.
set -euo pipefail

test -d /var/lib/timekpr/config || { echo "ERROR: /var/lib/timekpr/config missing (package layout changed?)"; exit 1; }
mkdir -p /usr/share/factory/var/lib
rm -rf /usr/share/factory/var/lib/timekpr
cp -a /var/lib/timekpr /usr/share/factory/var/lib/
echo "Factory copy of /var/lib/timekpr:"
find /usr/share/factory/var/lib/timekpr -printf '%M %p\n'

# dnf module cleanup only disables the COPR repo; remove the file
rm -f /etc/yum.repos.d/_copr:copr.fedorainfracloud.org:johanh:timekpr-next.repo
