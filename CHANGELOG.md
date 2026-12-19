# Changelog

All notable changes, newest first. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions follow [Semantic Versioning](https://semver.org/) for the system as a whole: the image,
the Ansible playbooks and the homelab tools ship together from `main`.

Every entry links its pull request. The reasons and the proof for each change are in the PR and
in the dated sections of [`docs/plan.md`](docs/plan.md).

## [1.0.1] - 2026-12-19

### Fixed
- Ctrl+Alt+T no longer opens a terminal for the kids. KDE re-registered the shortcut at every login
  from Konsole's system desktop files, so the image now removes it there. Proven with a real key
  press after a reboot on all 3 PCs. ([#177](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/177))
- `bootloader-update.service` no longer fails at every boot. It is skipped while bootupd has
  nothing to install, and fails loudly again when an update waits on the missing UEFI CA 2023
  certificate. ([#178](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/178), [#133](https://github.com/JesseHawkins/hawkins-kids-bazzite/issues/133))
- Five Ansible task names were cut off at ` #` (YAML reads it as a comment); now quoted.
- Two tests passed only on homelab: one depended on the time zone, one on uid 1000. CI found both.

### Added
- CI checks on every pull request: offline tests (in Fedora 45, as uid 1001), shellcheck, yamllint,
  Ansible syntax, generated menu check, and a gitleaks secret scan of the full history.
- Project docs: README, architecture, AI workflow, dependencies with a review calendar, security
  model, changelog, issue and PR templates.
- Test that runs every Ansible shell task through Ansible's argument splitter.

### Changed
- Image builds run only for `main`, never for tags.

## [1.0.0] - 2026-12-18: go-live

The system went to enforce mode for all three kids at 07:41.

### Added
- Enforce mode for all three kids. ([#159](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/159))
- Chores earn FUN: TidyQuest ticks go to a parent approval on ntfy, then become an award. ([#168](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/168), [#169](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/169), [#170](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/170))
- Firefox tab addresses in ActivityWatch (aw-watcher-web), and minutes per website in the weekly report. ([#165](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/165), [#166](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/166))
- Nightly maintenance window: updates staged at 22:00, reboot at 22:50 unless someone is using the PC. ([#151](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/151))
- Warnings the kids can read: one voice, centered over full-screen games at 5 and 1 minute and at "save now". ([#149](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/149), [#153](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/153), [#156](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/156))
- A game that Timekpr closes says why. ([#161](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/161))
- Dummy display plugs: remote desktop works with the monitor off; the plug turns off whenever a real monitor is connected. ([#176](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/176))
- `kidpc-input.py`: drive a kid's real screen (keys, mouse, screenshots) for tests. ([#163](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/163))
- Operator handover for an automated IT operator. ([#173](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/173))

### Changed
- Kid desktop: Bazzite Portal, Bazaar and Konsole pins removed; the lock and login screens use the kid's wallpaper. ([#160](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/160))
- Kid menu search offers no app installs and no commands. ([#162](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/162))
- The per-minute screen-time timer steps aside in enforce mode; the credit engine owns game time. ([#157](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/157))

### Fixed
- KDE donation pop-up for kids: the setting belongs in `kded5rc`, not `kded6rc`. ([#174](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/174))
- Konsole hidden from kid search. ([#164](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/164))

## [0.4.0] - 2026-12-17: fun credits

Two meters per kid (FUN for games and videos, PC TIME for everything), a bank, parent awards,
sales and a weekly report. Design: [`docs/credits-design.md`](docs/credits-design.md).

### Added
- Credit engine on each PC (every 30 s, root), first in observe mode, then enforcing for test accounts. ([#102](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/102), [#104](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/104), [#108](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/108))
- Parent commands from the phone over ntfy: awards, sick day, free day, notes. ([#105](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/105), [#107](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/107), [#119](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/119))
- FUN used up stops YouTube and web games in DNS. ([#109](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/109))
- "My Screen Time" page for the kids, with asks for more FUN. ([#112](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/112), [#114](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/114), [#144](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/144))
- One school calendar per school; parent-set days drive the Timekpr schedule and DNS windows. ([#103](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/103), [#106](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/106))
- Weekly report with sale proposals and Apply buttons. ([#117](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/117), [#118](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/118), [#129](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/129))
- Kindle wall display: meters, weather, family calendar. ([#116](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/116), [#120](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/120), [#121](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/121), [#122](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/122), [#124](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/124), [#126](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/126), [#127](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/127), [#143](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/143))
- Evidence: one screenshot when a rule is broken. ([#125](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/125))
- Guard alerts when the credit engine or the watcher stops, and restarts the watcher. ([#110](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/110), [#111](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/111))
- Family Screen Plan and parent cheat sheet. ([#115](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/115))

### Changed
- Wednesday FUN window starts at 14:15. ([#141](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/141), [#147](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/147))
- CI: the BlueBuild action is pinned by commit SHA. ([#130](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/130))

### Fixed
- Steam game ids always show as the game title. ([#146](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/146))
- Ansible "junk after the JSON data" warning: no pty for module runs (systemd 258+ writes a marker to the sudo pty). ([#131](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/131))

## [0.3.0] - 2026-12-14: web filtering and visibility

### Added
- Web games blocked in AdGuard outside the game window, per kid IP. ([#81](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/81))
- Full web block list; YouTube Shorts blocked; YouTube Restricted Mode. ([#83](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/83), [#87](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/87))
- Firefox VPN off; VPN and proxy domains blocked in DNS. ([#85](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/85), [#87](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/87))
- Alerts to the parents' phones (ntfy) and a Firefox guard timer. ([#88](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/88))
- Daily usage history per kid: data before any change in access. ([#91](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/91))
- Credit system design, from the usage data and the research. ([#92](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/92))

### Changed
- Kid PCs use AdGuard DNS only. ([#92](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/92))

### Fixed
- Minecraft counts as a game in Timekpr; a 1-minute lock bug; Melon Sandbox blocked. ([#79](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/79))

## [0.2.0] - 2026-12-06: screen time live

### Added
- Warnings at 15, 10, 5, 2 and 1 minutes; no more nightly notification flood. ([#63](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/63))
- School calendar picks the day's schedule; a homelab timer applies it daily. ([#64](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/64), [#69](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/69))
- Exact game windows with a per-minute timer. ([#68](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/68))
- 1Password forced in Firefox. ([#71](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/71))
- Printable wall schedule. ([#72](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/72))
- LMMS starter projects for the MIDI keyboard. ([#74](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/74))
- Web report from both AdGuard servers and Firefox history. ([#75](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/75))
- Tooling guide and menu list tool. ([#77](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/77))

## [0.1.0] - 2026-12-03: hand-off to Claude Code

### Added
- `CLAUDE.md` (working contract, autonomy and hard limits), `docs/plan.md` in the repo, Ansible tests. ([#41](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/41), [#55](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/55))
- Kid software catalog (48 Flatpak apps) and a generated kid start menu. ([#47](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/47), [#50](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/50), [#51](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/51), [#61](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/61))
- Principia and Gaia Sky. ([#52](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/52), [#54](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/54))
- In-school and out-of-school schedules; guest limits. ([#62](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/62))
- Removable build-phase sudo. ([#48](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/48), [#49](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/49))

### Security
- Only `wheel` can install or reconfigure Flatpaks (polkit). ([#59](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/59))
- Firefox DNS-over-HTTPS off and locked. ([#60](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/60))

### Fixed
- PlayTime override off, so games are limited. ([#56](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/56))
- Root cause of the `timekpra --userinfo` PLAYTIME mismatch documented. ([#42](https://github.com/JesseHawkins/hawkins-kids-bazzite/pull/42))

## [0.0.1] - 2026-12-02: bootstrap (by hand)

### Added
- BlueBuild image on Bazzite KDE, signed with cosign.
- Admin-only, key-only SSH; no sleep; screen lock defaults.
- `kidpc-sync.sh`, `kidpc-rebase.sh`, `kidpc-wake.sh`.
- Timekpr-nExT 0.5.11 in the image, with ostree fixes (factory copy of `/var/lib/timekpr`, group via sysusers).
- First Ansible playbook for Timekpr limits.

[1.0.1]: https://github.com/JesseHawkins/hawkins-kids-bazzite/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/JesseHawkins/hawkins-kids-bazzite/compare/v0.4.0...v1.0.0
[0.4.0]: https://github.com/JesseHawkins/hawkins-kids-bazzite/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/JesseHawkins/hawkins-kids-bazzite/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/JesseHawkins/hawkins-kids-bazzite/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/JesseHawkins/hawkins-kids-bazzite/compare/v0.0.1...v0.1.0
[0.0.1]: https://github.com/JesseHawkins/hawkins-kids-bazzite/releases/tag/v0.0.1
