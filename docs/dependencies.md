# Dependencies and versions

Everything this system runs on, where its version is set, and when to review it.
Versions marked **pinned** change only by a commit. The rest float with upstream on purpose
(security fixes arrive without work) and are recorded here as last seen.

Last read from the PCs and homelab: **Dec 19, 2026** (image `45.20261217`). Refresh the
"installed" columns with the commands in section 7.

## 1. Pinned (change by commit only)

| Component | Version | Where it is pinned | Integrity check | Why pinned |
| --- | --- | --- | --- | --- |
| Timekpr-nExT | 0.5.11 | `recipes/recipe.yml` (johanh COPR) | COPR package signature | Enforcer of all limits; 0.5.9+ needed for Python 3.14+ |
| awatcher (ActivityWatch for KDE Wayland) | v0.4.0, commit `c32ca62c` | `admin/build-awatcher.sh` | Built from source in a Fedora image pinned by digest; binary sha256 in `ansible/group_vars/kidpcs.yml` | Release files have no build attestations |
| Fedora build image for awatcher | `fedora@sha256:3d43eb8b…` | `admin/build-awatcher.sh` | Digest | Reproducible build |
| Principia (physics sandbox) | 2026.10.22 | `ansible/principia.yml` | sha256 of the AppImage | Not on Flathub |
| GeneralUser GS SoundFont | v2.0.3 (by commit) | `ansible/lmms.yml` | sha256 | LMMS starter projects |
| BlueBuild GitHub Action | v1.14.2, commit `141f3f31` | `.github/workflows/build.yml` | Commit SHA | Supply chain: a tag can move, a SHA cannot (#15) |
| CI actions and tools | see `.github/workflows/checks.yml` | same | Commit SHA, image tag | Same. The test job runs in `fedora:45` with Fedora packages, like homelab |
| gitleaks (secret scan) | v8.30.1 | `.github/workflows/checks.yml` | Container tag | Same |

## 2. Platform (floats with Bazzite `stable`, built daily)

| Component | Installed | Source |
| --- | --- | --- |
| Base image | `ghcr.io/ublue-os/bazzite:stable` | `recipes/recipe.yml` (`image-version: stable`) |
| Our image | `ghcr.io/jessehawkins/hawkins-kids-bazzite:latest`, 45.20261217 | Signed with cosign (`cosign.pub`) |
| Fedora | 45 | Bazzite |
| Kernel | 7.3.9-ogc1.1.fc45 | Bazzite |
| KDE Plasma / KWin | 6.8.4 | Fedora |
| systemd | 262.2 | Fedora |
| Python | 3.15.3 | Fedora |
| rpm-ostree / bootc | 2026.3 / 1.17.1 | Fedora |
| bootupd / shim / GRUB | 0.3.2 / 16.1-7 / 2.12-83 | Fedora (see #133 for the shim limit) |
| fwupd | 2.1.10 | Fedora |
| Mesa | 26.3.2 | Fedora |
| Flatpak | 1.18.6 | Fedora |
| ydotool (test input only) | 1.0.4 | Fedora |
| Steam | 1.0.0.87 | Bazzite |

## 3. Kid applications (Flatpak, system scope, from Flathub)

Listed in `recipes/recipe.yml`, generated from [`catalog/software.yml`](../catalog/software.yml).
Firefox comes with Bazzite; the other 48 come from our recipe. Flathub delivers updates nightly
through uupd. Versions as installed on Dec 19, 2026:

| App | Version | App | Version |
| --- | --- | --- | --- |
| Audacity | 4.0.2 | Mixxx | 2.5.6 |
| Blender | 5.3 | MuseScore | 4.7.5 |
| Blockbench | 5.2.4 | MyPaint | 2.0.1 |
| calibre | 9.20.0 | OBS Studio | 33.0.3 |
| Drum Machine | 2.2.0 | OpenShot | 4.3.0 |
| Elisa | 26.08.3 | Pencil2D | 0.7.2 |
| Firefox | 162.0.1 | Pinta | 3.1.2 |
| Foliate | 3.3.0 | Pixelorama | 1.2.4 |
| Gaia Sky | 4.0.2 | Prism Launcher (Minecraft) | 12.0.0 |
| GCompris | 26.2 | Rnote | 0.14.2 |
| GDevelop | 5.6.289 | Scratch | 3.32.0 |
| GIMP | 3.2.8 | Shotcut | 26.11.15 |
| Godot | 4.7.2 | Sonic Pi | 5.0.0 |
| Gwenview | 26.08.3 | Stellarium | 26.3 |
| Hydrogen | 1.2.7 | Sweet Home 3D | 7.5 |
| Inkscape | 1.4.4 | Tux Paint | 0.9.35 |
| Kamoso | 26.12.0 | Tux Typing | 1.0.4-2 |
| Kdenlive | 26.12.0 | TurboWarp | 1.17.1 |
| Keypunch | 7.0 | Twine | 2.12.0 |
| Koodo Reader | 2.4.6 | VLC | 3.0.24 |
| Krita | 5.3.5 | VMPK | 0.9.3 |
| KTurtle | 26.12.0 | Webcamoid | 10.0.0 |
| LeoCAD | 26.09 | Xournal++ | 1.3.8 |
| LibreOffice | 26.8.4.1 | Marble | 26.12.0 |
| LMMS | 1.2.2 | | |

## 4. Firefox extensions (forced by policy, `ansible/firefox-policy.yml`)

| Extension | Installed | Source | Purpose |
| --- | --- | --- | --- |
| aw-watcher-web | 0.6.1 | addons.mozilla.org, latest | Tab URLs for ActivityWatch (#94) |
| uBlock Origin | 1.77.4 | addons.mozilla.org, latest | Ads and YouTube Shorts off (#82) |
| 1Password | 8.12.50.20 | addons.mozilla.org, latest | Family password manager (#70) |

Extensions float: Mozilla signs them and Firefox updates them. The policy pins *which* extensions,
not their versions.

## 5. Homelab (runs `admin/` and Ansible)

| Component | Installed | Notes |
| --- | --- | --- |
| Fedora | 45 Workstation | |
| Python | 3.15.2 | Standard library only, plus PyYAML 6.0.3 and Pillow (wall display) |
| ansible-core | 2.22.0 | Fedora package |
| GitHub CLI | 2.104.0 | Issues, PRs, CI |
| Podman | 6.2.0 | awatcher build, gitleaks |
| git | 2.56.1 | |

## 6. Services on the LAN (outside this repo)

| Service | Role | Version tracking |
| --- | --- | --- |
| AdGuard Home (2 servers) | Kid DNS filter, per-client rules | Homelab stack, not this repo |
| ntfy | Alerts and parent commands | NAS, not this repo |
| TidyQuest | Chores that earn FUN | NAS, not this repo |
| UniFi gateway | DHCP, routing | Vendor firmware |

## 7. Review calendar (#17)

| When | Check | How |
| --- | --- | --- |
| Monthly, first Saturday | Timekpr-nExT build in the johanh COPR | `curl -s 'https://copr.fedorainfracloud.org/api_3/package/?ownername=johanh&projectname=timekpr-next&packagename=timekpr-next&with_latest_build=True' \| python3 -c "import json,sys; print(json.load(sys.stdin)['builds']['latest']['source_package']['version'])"`. Bump in `recipes/recipe.yml`, test on Leo |
| Monthly | awatcher release | `gh api repos/2e3s/awatcher/releases/latest -q .tag_name`. Bump `TAG` and `COMMIT`, run `admin/build-awatcher.sh`, update `awatcher_sha256` |
| Monthly | Principia release | `gh api repos/Bithack/principia/releases/latest -q .tag_name`. Update version and sha256 |
| Daily (automatic) | GitHub Actions versions | Dependabot opens PRs (`.github/dependabot.yml`); keep the SHA pin and the version comment |
| On each Fedora major (about April and October) | Base image, Python, ansible-core | Bazzite moves `stable` to the new Fedora; run `bash ansible/tests/run.sh` on homelab and watch the first nightly update on Leo |
| Quarterly | HP BIOS and the UEFI CA 2023 certificate (#133) | HP SoftPaq page for ProDesk 600 G3 (P07); `fwupdmgr get-updates` on a PC |
| Any time a check fails | `systemctl --failed` on the PCs | A failed `bootloader-update.service` means a bootloader update is waiting on the certificate |

Refresh the installed versions:

```bash
ssh jesse@kidpc-leo 'rpm-ostree status --booted; rpm -q timekpr-next plasma-workspace systemd python3 bootupd shim-x64'
ssh jesse@kidpc-leo 'flatpak list --system --app --columns=application,version'
python3 --version; ansible --version | head -1
```
