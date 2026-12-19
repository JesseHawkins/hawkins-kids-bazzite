# Kids' Linux PCs: plan

Three identical HP ProDesk 600 G3 SFF desktops (board 82B4, BIOS P07 02.47, read from
firmware, not the case label) run Bazzite KDE from a custom BlueBuild image. Goal: works
for the kids, stays patched, needs no daily admin.

This file is the source of truth for design and decisions. Open work lives in
[GitHub issues and milestones](https://github.com/JesseHawkins/hawkins-kids-bazzite/milestones).
It replaces the "Kids Linux PCs: Plan of Attack" Claude Doc (frozen Dec 2, 2026).

## How it works

| Layer | What goes there | How it changes |
| --- | --- | --- |
| Image (`recipes/`, `files/`) | OS, system packages and services, defaults, lock-downs, Flatpak list, timers | Commit, green build, `admin/kidpc-sync.sh` (or Bazzite's own daily update) |
| Ansible (`ansible/`) | Per-PC and per-kid settings: Timekpr limits, KRdp, accounts, secrets, one-off fixes | `ansible-playbook` from homelab |
| By hand, per PC | BIOS, account icons, wallpaper, Night Color, brightness, Steam logins | Recorded in this file |
| Never in the repo (public) | Passwords, private keys, tokens | Ansible Vault or prompts |

The image is rebuilt on every push (except `**.md`, `admin/**`, `ansible/**`) and nightly at
06:00 UTC to pick up upstream Bazzite. Each PC follows `ghcr.io/jessehawkins/hawkins-kids-bazzite:latest`
(signed). `rpm-ostree upgrade` stages the new build; it takes effect at reboot; the previous
deployment is kept for rollback.

**ostree rule (learned Dec 2):** a package's files under `/var` and groups made by its `%post`
reach a PC only on a fresh install. For such packages, ship a factory copy under
`/usr/share/factory` restored by `tmpfiles.d` (`C`), and groups via `sysusers.d`. See
`files/scripts/timekpr-ostree.sh`.

**/etc rule:** an image update replaces a file in `/etc` only if it is unchanged locally. For
config a daemon rewrites (for example `/etc/timekpr/timekpr.conf`), manage it with Ansible.

## Kid menu

`catalog/software.yml` is the source. `python3 catalog/gen_menu.py` writes the KDE menu
(`/etc/xdg/menus/plasma-applications.menu`), folder `.directory` files and one kid-named launcher
per app under `files/system/`. Kid folders hold launchers named for what the app does. Everything
else sits in one top-level folder, **System Administration** (Settings and Rules, Updates and
Software, Disks and Monitoring, Remote and Network, Game Tools, Terminal and Help). A catch-all
`More` folder at its end collects any entry not placed, so new software never shows up in a kid
folder. Offline test: copy the output to a temp tree on a PC and run
`XDG_MENU_PREFIX=plasma- XDG_CONFIG_DIRS=<tree>/etc/xdg:/etc/xdg XDG_DATA_DIRS=<tree>/usr/share:... kbuildsycoca6 --menutest`.
Check generated files are current: `python3 catalog/gen_menu.py --check`.

## Admin routine

Image change:

1. Branch, commit, open a PR. The PR build must be green.
2. Merge to `main`, wait for the green build.
3. From homelab: `bash admin/kidpc-sync.sh` (or one PC: `bash admin/kidpc-sync.sh kidpc-leo`).
4. Expected summary: `All PCs in lockstep with the latest image.`

The sync script reboots any PC that received an update, which logs the kid out.

Per-PC change: `cd ansible && ansible-playbook <playbook>.yml --check -l kidpc-leo`, then without
`--check`, then all PCs. A second run must report `changed=0`.

| Tool | Use when | What it does |
| --- | --- | --- |
| `admin/kidpc-sync.sh` | After every green build | Pulls latest image, reboots only updated PCs, confirms new version booted. Re-runnable |
| `admin/kidpc-rebase.sh` | New or rebuilt PC on stock Bazzite | Stock to unverified to signed, rebooting as needed. Re-runnable |
| `admin/kidpc-wake.sh` | A PC is off | Wake-on-LAN with each PC's MAC |
| `provision-kidpcs.sh` (not in repo) | New or rebuilt PC, after rebase | Kid password, guest account, kid out of wheel, Homebrew to jesse, homes 700. Holds passwords: fill in, run, `shred -u`. To be replaced by Ansible |
| `ansible/build-sudo.yml` | Build phase (#11) | Adds or removes `/etc/sudoers.d/90-jesse-build` (passwordless sudo for `jesse` only). Remove with `-e state=absent` when the build ends |
| `ansible/lockdown.yml` | M4 (#18) | Blocks `flatpak --user` installs for the kid and guest: root-owned read-only `~/.local/share/flatpak` with user-owned `db/` and `overrides/`. Stops if install data exists. Re-run after adding a kid |
| `ansible/firefox-policy.yml` | M4 (#20) | Writes `policies/policies.json` into the Firefox Flatpak systemconfig extension folder (in `/var`). DoH off and locked. 1Password extension force-installed (#70, proven on leo Dec 5: headless profile shows it active, version 8.12.46.29; Firefox updates it from addons.mozilla.org). ActivityWatch extension comes with #31 |
| `ansible/principia.yml` | Principia version change | Pinned AppImage in `/usr/local/lib/principia/`, sha256 checked. Change `principia_version` and `principia_sha256`, re-run |
| `ansible/timekpr.yml` | Limits change or school/break switch | Timekpr global settings and each kid's limits; reads, changes only differences, verifies |

Scripts run from homelab as `jesse`, not with sudo; each asks for the sudo password once.

Rebuild order for one PC: stock Bazzite with `jesse` as first account, `kidpc-rebase.sh`,
`provision-kidpcs.sh`, remote desktop (below), Ansible playbooks, restore home from the NAS.

## Decisions

| Area | Decision |
| --- | --- |
| Distro | Bazzite KDE desktop (Fedora Atomic), currently Fedora 45, Python 3.15 |
| Image | Custom BlueBuild image, public on ghcr.io, no secrets baked in |
| Per-PC config | Ansible (`ansible-core` 2.22 from Fedora) from homelab over SSH |
| Firmware | Latest BIOS, UEFI only, Secure Boot on, BIOS password, USB and network boot off |
| Disks | 512 GB NVMe holds everything. HDD: local backups and overflow Steam library |
| Encryption | None |
| Accounts | `jesse` admin (wheel), one standard account per kid on their own PC, `guest` on every PC (reset on logout: planned) |
| Installs | Admin only. Steam game installs allowed |
| Steam | Steam Families. One guest Steam account in the 6th slot. Visiting adults use their own login |
| Steam downloads | LanCache on the NAS plus Steam Local Network Game Transfers |
| Filtering | Homelab DNS filtering, per-client schedules, always-allowed school list. Browser DoH off by policy |
| Screen time | Timekpr-nExT 0.5.11 (johanh COPR, pinned). PlayTime with override **off**: only games are limited (the game process is killed when its time is used up, the session stays open); homework is free inside allowed hours. Override ON is wrong for this goal: it never kills the game (proven on leo, #5). Lockout: **lock**. `jesse` excluded. Two schedules, same for all kids (in school, out of school; switch with `-e timekpr_schedule=...`); `guest` has the kids' limits. PC hours use minute precision; game windows are enforced as whole hours (unaccounted `!` hours kill game processes, proven on leo Dec 3) and rounded inward |
| Tracking | ActivityWatch with force-installed browser extension, into Grafana |
| Monitoring | Central dashboard (Uptime Kuma or Grafana). Alerts via ntfy or email |
| Updates | Automatic. Image rebuilt daily |
| Reboots | Nightly 3 AM with Wake-on-LAN; postpone once if in use, alert, force next night |
| Backups | Restic nightly to NAS, second copy on local HDD |
| Remote access | SSH: `jesse` only, key only, root off (in image; key at `/usr/share/hawkins/ssh/jesse.pub`). KRdp per kid, viewed with Remmina. PCs never sleep; screen locks after 5 min |
| Minecraft | Java via Prism Launcher. Homelab Java server with Geyser and Floodgate, whitelist on |
| Kid software | Catalog in `catalog/software.yml`: 8 categories, 27 folders, 55 apps, named by what they do. 46 Flatpaks (Flathub), 7 web tools, Gaia Sky (replaces Celestia, which is in no repo), Principia (pinned AppImage via `ansible/principia.yml`; replaces Algodoo, which has no Linux build and only a fragile Wine route). Work in milestone M8 (#43 to #46). Measured on leo Dec 3: all 46 Flatpaks add about 13.5 GB (9.7 to 23.2 GB in `/var/lib/flatpak`) |
| Printing | Existing driverless network printer and scanner |

## Status

- **Dec 1:** Section 1 (baseline) complete. All three PCs boot the signed image; accounts,
  BIOS lockdown, Steam (Portal 2 verified), KRdp, no sleep, WOL, SSH lockdown verified.
  Set by hand per PC: account icons, wallpaper, Night Color sunset/sunrise, brightness 70%,
  admin full name Jesse Hawkins.
- **Dec 2:** Timekpr-nExT 0.5.11 in the image with ostree fixes; daemon running on kidpc-leo.
  Ansible playbook applied to kidpc-leo: hours, lock, game limits, activities live.
  Open: `--getuserinfo` vs saved-file mismatch (#2), finish leo (#3), game mask and lockout tests (#4, #5), rollout to ruby and juno (#9).

## Lessons from the build

- Ansible's `Module invocation had junk after the JSON data` came from pam_systemd (systemd 262 on the PCs): it
  writes an OSC 3008 context marker (`ESC ]3008;end=<id> ESC \`) when a sudo session on a pty closes. Ansible
  used `ssh -tt` for become. `usetty = False` in `ansible.cfg` removes the pty and the warning (#13).
- The first account created at install gets `wheel` and owns Homebrew. Create `jesse` first.
- The cosign key must have no password, or the build fails with `decrypt: encrypted: decryption failed`.
- `timekpr-next` is not in Fedora's repos; it comes from COPR `johanh/timekpr-next`.
- BlueBuild `dnf` module `cleanup: true` only disables a COPR repo; delete the file in a script.
- `timekpra --getuserinfo` (0.5.11 on Python 3.15) shows `PLAYTIME_ENABLED`,
  `PLAYTIME_LIMIT_OVERRIDE_ENABLED` and `PLAYTIME_UNACCOUNTED_INTERVALS_ENABLED` as `False`
  while the saved file `/var/lib/timekpr/config/timekpr.<user>.conf` and the daemon log have
  the real values. Cause (#2, from the installed code on leo): the server sends the values as
  `dbus.Boolean`; the client tests `str(value).lower() == "true"`
  (`client/admin/adminprocessor.py:407`); `str(dbus.Boolean(True))` is `"1"`, so it prints
  `False`. Shown on leo with python3-dbus 1.5.1 and Python 3.15.2. Not yet run against a live
  `--getuserinfo` with a `False` value, and not checked on other Python versions. The
  display is wrong; the daemon and saved file are right. TRACK_INACTIVE and HIDE_TRAY_ICON
  use the same code, so expect the same display error. The playbook trusts the saved file.
- Timekpr PlayTime **override** means "account PlayTime instead of normal activity". In the daemon
  (`server/interface/dbus/daemon.py`) a game is killed only when `isPTAccounted` is true, and
  `isPTAccounted = not override`. With override on, an exhausted PlayTime limit kills nothing.
  Proven on kidpc-leo Dec 3 with a surrogate process named like a Lutris wrapper: override on, spent
  60 s of a 40 s limit, process alive; override off, daemon logged `killing 1 PT processes`, process
  gone, session still unlocked. Lock lockout outside allowed hours also proven (leo locked at 21:33,
  Thursday hours end at 20:00).
- PlayTime activity masks: Steam `reaper SteamLaunch AppId=`, Prism `PrismLauncher/NewLaunch\.jar`,
  Lutris `lutris-wrapper` (`setproctitle` in `share/lutris/bin/lutris-wrapper`). Prism UI alone is
  not counted (tested on leo).
- Timekpr matches only the first 512 chars of a cmdline (`TK_MAX_CMD_SRCH`, `playtime.py`). The old
  Prism mask `org.prismlauncher.EntryPoint` sits at char about 10,600, after the classpath, so
  Minecraft was never counted or killed (#78; Ruby played Dec 9 08:12 to 15:48, window 13:45).
  `NewLaunch.jar` is the first classpath entry, at char about 390 with Prism's default JVM args.
  Proven on leo Dec 14 00:07, outside the window: a surrogate with the real argument layout was
  killed in 2 s; a control with `EntryPoint` only at the end survived. Timekpr also strips `[` `]`
  from masks.
- A full Timekpr hour is minutes 0 to 60. `8[30-59]` locked the PC from 08:59 to 09:00 (leo, Dec 13).
  The first partial hour is now written `8[30-60]` (#78).
- Testing Timekpr over ssh: a locked screen counts as inactive and the 5-minute autolock relocks at
  once with no input. Disable autolock for the test user, then remove the override (see #5).
- Read hardware and state from the system, not labels or assumptions.

## Remote desktop (KRdp), per kid, per PC

Works only while the kid is logged in **and** a monitor (or dummy plug) is attached. The
approval must exist before KRdp starts; if it was running, log the kid out and in.

1. Sleep is blocked and the screen locks after 5 minutes (both in the image). Verify sleep is
   blocked; expected `s "no"`:
   `busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager CanSuspend`
2. Open the port: `sudo firewall-cmd --permanent --add-port=3389/tcp && sudo firewall-cmd --reload`
3. With the kid logged in, pre-approve (prints nothing on success):
   `sudo machinectl shell KIDNAME@ /usr/bin/flatpak permission-set kde-authorized remote-desktop "" yes`
4. Verify: `sudo ls -l /var/home/KIDNAME/.local/share/flatpak/db/kde-authorized` (323 bytes, owned by the kid).
5. As the kid: System Settings, Remote Desktop: enable, add username and password, tick Autostart.
6. Check: `ss -tln | grep 3389`. Connect from homelab with Remmina (RDP, server `kidpc-NAME`).

Troubleshooting:

- Connects then drops in about 20 ms: `sudo journalctl -b --since "-5 min" | grep -i krdp`.
- `Could not start screencast session, error code 2`: approval missing or KRdp started first.
- Dropped after idle: the PC slept; check the sleep config.
- `pam_unix ... setuid failed`: harmless.
- `flatpak permission-show` through `machinectl shell` prints nothing even when set; check the db file.

## Notes: terminal pins (parked)

Hiding the Konsole menu entry does not remove its pins. Parked until the final start menu and
taskbar layout is set. Drafts (tested offline only) in `admin/drafts/`.

| Pin | Default for new profiles (in /usr) | Per-user copy |
| --- | --- | --- |
| Taskbar | `/usr/share/plasma/layout-templates/org.kde.plasma.desktop.defaultPanel/contents/layout.js`. `bazzite-pins.js` only fills an empty taskbar, once per user | `launchers=` in `~/.config/plasma-org.kde.plasma.desktop-appletsrc` |
| Start menu Favorites | `/usr/share/kde-settings/kde-profile/default/xdg/kicker-extra-favoritesrc` | `ResourceLink` rows in `~/.local/share/kactivitymanagerd/resources/database`, plus `ordering=` in `~/.config/kactivitymanagerd-statsrc` |

Leo's profile has `test-backup/` and `working-backup/` copies of the activity database from an
earlier attempt. Konsole was launched from Leo's start menu on Nov 30 at 5:10 PM.

## Notes: Timekpr-nExT

- Maintained upstream (0.5.11, Oct 17 2026), single maintainer, KDE Wayland supported.
  Alternatives checked: LiFE Parental Control (beta, poor fit for an immutable image), GNOME 50
  screen time (GNOME only), limit-computer-time (no per-game limits).
- Needs 0.5.9+ (older crashes on Python 3.14+).
- Daemon `timekpr.service`; tray client `timekprc` (autostart); admin CLI `timekpra`.
  Global config `/etc/timekpr/timekpr.conf`; per-user `/var/lib/timekpr/config/`, usage `/var/lib/timekpr/work/`.
- KDE counts a locked screen as inactive; the 5-minute autolock caps idle counting.
- Game masks (enhanced monitor, full command line): Steam games run under
  `reaper SteamLaunch AppId=<id> -- <game>`; Prism and Lutris masks are unverified.

## Recovery

1. Install stock Bazzite from USB (temporarily re-enable USB boot).
2. `admin/kidpc-rebase.sh`.
3. Ansible playbooks.
4. Restore the kid's home folder from the NAS.

## Lockdown (M4)

- Polkit rule `files/system/etc/polkit-1/rules.d/50-hawkins-kids-lockdown.rules` denies Flatpak install, remove, update and remote changes for non-wheel users. Tested with `pkcheck` as a kid session.
- Polkit cannot stop `flatpak --user` installs (no authorization needed). `ansible/lockdown.yml` blocks them by folder permissions.
- Lesson: locking only `~/.local/share/flatpak/repo` breaks `flatpak run` for system apps (opens the broken user repo). Lock the parent folder and keep `db/` and `overrides/` user-owned.
- Lesson: malcontent app filters are not usable here. `malcontent-client` reports "App filtering is globally disabled" and the package is not in the image.
- Firefox policy lives in `/var/lib/flatpak/extension/org.mozilla.firefox.systemconfig/x86_64/stable/policies/`. Proven on leo: headless `about:policies` shows DNSOverHTTPS Enabled false, Locked true. Only Firefox is installed; no Chromium policies needed.

## Screen-time schedules (Dec 3)

- Source of truth: `timekpr_schedule_sets` in `ansible/group_vars/kidpcs.yml`. Times as `HHMM-HHMM`. Switch: `ansible-playbook timekpr.yml -e timekpr_schedule=out_of_school`.
- Timekpr allows one interval per hour, so it cannot express a game window like 16:15 to 19:30 (upstream docs, confirmed on leo). Decision (Jesse, Dec 4, Q24 C): exact windows come from `hawkins-screentime.timer`, every minute, running `/usr/local/libexec/hawkins-screentime` (source `ansible/files/hawkins-screentime.py`, schedule `/etc/hawkins/screentime.json`, both from `ansible/tasks/screentime-timer.yml`). Outside the window it sets remaining game time to 0 (Timekpr kills the game). At the first minute inside it grants the window length, once per day. If a game runs late, it caps the time to the minutes left so the 15/10/5/2/1 warnings line up. Hours stay normal (no `!`). PC hours keep minute precision (`7[30-60]`).
- Proven on leo, Dec 4: temporary window 08:31 to 08:34 opened at 08:31:00 and closed at 08:34:00 (journal). Not proven: a real game killed at the window end (same kill path as the Dec 3 limit test).
- Lesson: with `PLAYTIME_UNACCOUNTED_INTERVALS_ENABLED` False, game processes are killed in `!` hours within 5 seconds and the session stays open (leo, Dec 3).
- The schedule is picked from the kid's school calendar in `local/calendars/` (plain text, `out of school: YYYY-MM-DD to YYYY-MM-DD`, everything else is in school; per school since Dec 15, #97) on every `timekpr.yml` run; force one with `-e timekpr_schedule=...`. A daily timer on homelab (Jesse, Dec 4, Q25 A) runs the playbook at 00:10: `bash admin/kidpc-schedule-timer.sh install|remove` (user units in `admin/systemd/`, linger is on). It needs passwordless sudo on the PCs, so it stops working when `build-sudo.yml` is removed: before that, decide how it authenticates (Ansible Vault, #30). 2026-27 break dates entered Dec 15.

## Warnings before time runs out (Dec 4)

- Jesse wants warnings at 15, 10, 5, 2 and 1 minutes, for game time and for the day's clock. Timekpr does this itself: client settings `NOTIFICATION_LEVELS` and `PLAYTIME_NOTIFICATION_LEVELS` in each user's `~/.config/timekpr/timekpr.conf` (`seconds[priority]`, 3 low, 2 warning, 1 important, 0 critical). Set by `ansible/timekpr.yml`; new accounts get them from `/etc/skel`.
- Lesson: for normal time the first level after login is silent (client code ignores the first level change), so the list starts with a silent `3600[3]`. Game time has no such gap. Proven on leo: 15-minute warning fired for both.
- Lesson: this also answers #57. Game-time warnings do work. The old test never crossed the default 180 s level.
- Lesson: at 0 time left the server sends a critical "0 seconds left" message every `TIMEKPR_FINAL_NOTIFICATION_TIME` seconds. Default 60 gave about 60 per hour all night while the PC was locked out. Now 3600. Measured on leo: 0 such messages in 3 minutes. Critical messages ignore the client's "show all" switch, so only the server value can fix it.
- Plasma keeps notification history in memory. To clear a backlog: `systemctl --user restart plasma-plasmashell.service` as the kid.
- A real Steam game is counted by the `reaper SteamLaunch` mask and killed at the limit (leo, Dec 4, Portal 2). Steam itself and the session stay up.

## Dec 5: go live, usage report, wall sheet

- All three PCs are in service. Screen-time limits and the game-window timer are on for leo, ruby and juno (ruby's timer had been stopped at 08:20 and her hours were open until the 16:30 apply; `timekpr.yml` second run `changed=0`).
- Wall sheet for the kids: `python3 admin/make-schedule-sheet.py`, then headless Chrome to `docs/house-schedule.pdf` (B&W, letter landscape). Times come from `kidpcs.yml`; re-run after any schedule change.
- Usage report: `bash admin/kidpc-usage.sh` shows each PC's time today and each Steam game session.
- Lesson: Timekpr `PLAYTIME_SPENT_DAY` is not true play time on PCs where `hawkins-screentime` runs. `--setplaytimeleft` rewrites spent. Leo showed 26 min spent against about 64 min of Factorio. The report sums Steam sessions instead. Minecraft and Lutris are not in that sum.
- Lesson: ActivityWatch (#31) on Plasma Wayland needs a window watcher that supports KWin. The official `aw-watcher-window-wayland` does not (KDE closed the wlr-foreign-toplevel request as intended). The third-party `awatcher` lists a KWin feature; not tried yet.


## Dec 5: LMMS starter projects (#73)

- Three projects in `~/Documents/lmms/projects/` on each PC: `1 Piano Keys`, `2 Drum Pads`, `3 Band` (pads = GM drum kit, keys = synth pad, a beat and bass play by themselves). Source: `python3 admin/make-lmms-projects.py` writes `ansible/files/lmms/`; `ansible/lmms.yml` installs them and the GeneralUser GS SoundFont (commit and sha256 pinned, free to use and copy). Kids' saves are never overwritten (`force: false`).
- Proven: all three load in LMMS 1.2.2 and render sound headless. The installed Band renders as `leo` (rms 2706). A project with a wrong SoundFont path renders silence, so the sound really comes from the SoundFont.
- LMMS in the Flatpak uses `~/Documents/lmms` as its working folder (kid `.lmmsrc.xml`), not `~/lmms`.
- Not proven: live input from the MPK Mini MK II. LMMS stores each track's MIDI input as the ALSA port name with the client number (for example `24:0 MPKmini2:MPKmini2 MIDI 1`). The number changes between PCs and plug orders, so a saved project cannot pick the controller reliably. Options: connect once in the GUI per project, or route the controller to the stable `14:0 Midi Through` port (udev rule) or use amidiminder. Needs a test with the controller.
- Not proven: the controller's MIDI channels for keys and pads, and the knob CC numbers. Keys and pads currently listen on any channel.

### Dec 5: MIDI README and Minecraft account on all PCs
- `ansible/files/lmms/README.md` is installed as `~/Documents/lmms/projects/README - MIDI controller.md` by `lmms.yml` (always overwritten, so edits reach the PCs).
- Minecraft (Prism Launcher): Jesse's wife's Microsoft account (profile `Pontouf1`) was set up on Juno. Copied by hand to leo and ruby (not in Ansible, tokens must stay out of the repo):
  assets, libraries, java, meta, the `26.3` instance (no saves, no logs), metacache merged, `accounts.json` with the Microsoft account only (the offline `Juno` account was not copied). Backups: `accounts.json.bak-<date>`, `metacache.bak`.
- Proven: on leo, as `leo`, Prism launched `26.3` and the game log shows `Setting user: Pontouf1`. No display, so the game stopped at the window step.
- Not proven: launch with the network off; launch on ruby; Microsoft token refresh from three PCs at once.

### Dec 6: web game blocklist and web report (#33)
- Decision (Jesse, Dec 6): all gaming counts against game time: web, Steam, Lutris, Flatpak. Web games get a timed blocklist (blocked outside the game window, allowed inside). No allowlist, no internet cutoff.
- `admin/webgames-blocklist.txt`: starter list, about 95 domains. `[block]` = game portals, .io games, Roblox, cloud gaming, emulators. `[ask]` = learning sites that are also games (ABCya, Coolmath, Blooket, Kahoot, Scratch, chess). Every domain resolved on Dec 6 except one dead one, removed. Steam, Minecraft and Microsoft login domains are left out on purpose.
  Cross-check: UT1 `games` list (33,741 domains) has 73 of the block entries. UT1 is too noisy to use as a blocklist (casinos, `steampowered.com`, `minecraft.net`).
- `python3 admin/kidpc-web-report.py [--hours 24] [--top 40] [--kid ruby] [--all]`: reads the AdGuard Home query log (read only, creds from the homelab env file, `-k` for the self-signed cert), maps client IPs .20/.21/.22 to juno/leo/ruby, and ranks sites by minutes seen. Sections: per kid, block-list hits, ask-list hits, top unlisted sites. AdGuard keeps 7 days.
- Lesson: AdGuard's `oldest` field is the oldest entry in the whole log, not in the page. Do not stop paging on it.
- Not done: the timed blocklist itself (AdGuard rule toggle at the game window edges). Blocklist goes into AdGuard only after Jesse reviews the list.
- Dec 14 (#78): added `miniplay.com` and `minijuegosgratis.com` (Melon Sandbox). Leo opened it in Firefox right after Timekpr killed a Steam game outside the window, about 107 min in the week of Dec 7.

### Dec 6: report reads both AdGuard servers and Firefox history
- Why (Jesse): DNS alone misses sites. Proven on the PCs: each resolver caches lookups, so 29% (leo), 17% (ruby) and 40% (juno) of lookups never reach AdGuard (`resolvectl statistics`, since boot).
- Gap found: the PCs use both AdGuard servers. Leo's recent lookups were on the replica (.251), which the first report never read. Reading both took leo from 5,179 to 12,556 queries in 24 hours.
- Second source: Firefox `places.sqlite` (+ wal) per kid, read over ssh with sudo and deleted after. Path: `~/.var/app/org.mozilla.firefox/config/mozilla/firefox/*.default-release/`. `moz_places_metadata.total_view_time` (ms) is real time on page; `moz_historyvisits` gives page loads, titles and times.
- Proven example: leo played Iron Snout on `ironsnoutonline.github.io` (14 min), Melon Sandbox (41 min), GameSnacks, Ragdoll Hit. DNS showed only `github.io` for the first. Hosting domains (`github.io`, `itch.io`, `netlify.app`, ...) are therefore kept to the subdomain.
- Report also lists "LOOKS LIKE A GAME, NOT LISTED" (page title or name matches game words) to help tune the blocklist.
- Blind spots: private windows, history the kid cleared, non-Firefox apps. Options not done yet: Firefox policy `DisablePrivateBrowsing`, a daily history snapshot outside the repo (the data is about the kids, keep it out of git).
- Flaw: AdGuard's query log API sometimes ends early at a different point each run (empty page mid-log). The report rereads up to 4 times per server and prints a WARNING when the log does not reach the window start.
- History needs `ssh jesse@kidpc-<kid>` with passwordless sudo, which goes away with `build-sudo.yml` (#30).

### Dec 14: web games blocked in AdGuard outside the game window (#80)
- Request (Jesse, Dec 14): block web game sites during non-gaming hours, only on the three kid PCs. A whitelist comes later (#33).
- Why: Leo opened Melon Sandbox in Firefox each time Timekpr killed a Steam game outside the window (about 107 min in the week of Dec 7).
- How: `admin/kidpc-webgames-dns.py`, every minute from the homelab user timer `kidpc-webgames.timer` (installed with `kidpc-schedule-timer.sh`). Windows come from `group_vars/kidpcs.yml` and the kid's school calendar in `local/calendars/` (same code as the PCs). It writes one managed section at the end of the origin's custom rules: `||<domain>^$client=<IPs of kid PCs outside their window>` for every `[block]` domain. It writes only when the section changes. The replica copies it through adguardhome-sync.
- Clients are IPs from homelab name resolution (`kidpc-*.localdomain`). AdGuard has no persistent clients for the PCs. If a name does not resolve, the run fails and keeps the last state.
- Proven Dec 14, 07:20: origin `check_host` gives `FilteredBlackList` for miniplay.com, minijuegosgratis.com and itch.io for .21, and `NotFilteredNotFound` for another LAN client (.62). A forced in-window time (`--at 16:20`) emptied the section and unblocked .21. On kidpc-leo, `resolvectl query miniplay.com` gives `0.0.0.0` from both .250 and .251. The 248 existing rule lines were unchanged (backup in `local/`). No `@@` allow rule overlaps a `[block]` domain.
- Limits: the replica lags up to about 4 minutes. The PC's resolver and Firefox cache answers for the record TTL (seconds to minutes). A game page that is already loaded keeps running without DNS. Private windows are covered (DNS is per PC). The timer runs the repo clone as checked out on homelab.

### Dec 14: full web block list and YouTube Shorts block (#82)
- Request (Jesse, Dec 14): block time-wasting, high-dopamine web games and doom scrolling; block YouTube Shorts, or all of YouTube outside the game window if Shorts cannot be blocked. Goal: outside game time the PCs are tools to create and learn.
- Block list sections: `[block]` (137 domains) and `[block-services]` (20 AdGuard service IDs: TikTok, Instagram, Facebook, Snapchat, X, Reddit, Twitch, ...) outside the game window; `[always]` (78 domains: gambling, sweepstakes casinos, betting and prediction markets, pack rips and case opening, item-generator scams, stranger chat, AI companions, web proxies, YouTube mirrors) and `[always-services]` (11 IDs: dating, OnlyFans, 4chan, Kik, betting brands) at all hours. `[ask]` lists Discord and streaming video, not blocked.
- Domains come from the kids' Firefox history of Dec 7 to 13 (seven Melon Sandbox domains, Iron Snout, Getaway Shootout, Ragdoll Hit, PackDraw, Courtyard, Underdog, a "free items" generator) plus known portals. Every domain resolved on Dec 14 (one dead one, trovo.live, removed). None overlaps an existing `@@` allow rule.
- Service IDs expand at run time from AdGuard's `/control/blocked_services/all` (maintained by AdGuard; 295 KB, 0.08 s). Rules with `$` get `,client=`; allow and `dnsrewrite` rules are skipped. An unknown ID is skipped with a warning; an empty service list stops the run (last state stays).
- Section: about 1,050 rules (150 always, 896 outside the window). Proven Dec 14: outside the window the origin blocks Instagram, Reddit, Twitch, kick.com, Melon Sandbox, Iron Snout for .21 but not for .62; inside the window (forced time) game and social sites open and casinos, PackDraw, character.ai, proxies and yewtu.be stay blocked. YouTube, googlevideo, ClassLink, Zearn and BeepBox are never blocked. Jesse's 248 rule lines unchanged.
- YouTube Shorts (Firefox policy, all hours, three layers): `WebsiteFilter` blocks `*://*.youtube.com/shorts*` and `*://*.youtube.com/*/shorts*` (no proceed button); uBlock Origin (force-installed, private windows too) with the "Hide YouTube Shorts" list (gijsdev, 2.5k stars) and own filters that hide `a[href^="/shorts/"]`, Shorts lockups and the `ytd-shorts` player.
- Proven on leo (headless Firefox 162 driven over Marionette, fresh profile): policy active; uBO 1.77.4 and 1Password installed; `/shorts/ID` and a channel Shorts tab show `blockedByPolicy`; a search for the word "shorts" still loads; search results show 0 of 58 Shorts links (baseline without policy on homelab: 26 of 26 visible); the 7 hidden result cards were all Shorts; a regular video plays.
- Not done on purpose: a uBO network filter on the Shorts API. YouTube preloads Shorts with the search page: no API call when a Short opens (measured), so such a filter proves nothing.
- Weak spot: uBO's big power button cannot be hidden by policy. A kid who turns uBO off on YouTube sees Shorts links until Firefox restarts (`trustedSiteDirectives` is reset at every start). Direct Shorts addresses stay blocked. Shorts visits land in Firefox history, so the web report shows them.
- Also in the policy: kids cannot add extensions (`"*"` allows only dictionaries, language packs and themes; proxies and VPN add-ons skip the DNS filter); new tab has no news stories or sponsored tiles.

### Dec 14: Firefox VPN off, Bored Button blocked (#84)
- Leo's history, Dec 14 (home from school): at 10:40 he opened the panel of Firefox's built-in VPN (IP Protection, Firefox 149+) and its help page. State `unauthenticated`: it needs a Mozilla account, and he has none. A running VPN would skip every AdGuard block.
- Fix: policy `IPProtectionAvailable: false` (key in policies-schema.json of Firefox 162; restart required).
- At 13:21 he searched "boredbutton" and opened its random time-waster sites. Added `boredbutton.com`, `theuselessweb.com` and the games he reached to `[block]`.
- Lesson: the Firefox history is the truth for what a kid did. The DNS log of a kid IP also holds homelab tests run on that PC.

### Dec 14: YouTube Restricted Mode, VPN DNS block, replica written directly (#86)
- Jesse, Dec 14: enable YouTube Restricted Mode. Global AdGuard Safe Search for YouTube stays off (Jesse, Nov 18); the kid PCs get it by client-scoped DNS rewrites (`|www.youtube.com^$dnsrewrite=NOERROR;CNAME;restrictmoderate.youtube.com,client=...`) for Google's five YouTube names. List section `[youtube-restricted]`.
- Moderate, not strict. Tested Dec 14 by fetching watch pages through each restrict host: both modes hide the Scorn horror videos Leo watched; strict also hides Kurzgesagt (immune system), Mark Rober (glitter bomb) and "The Egg". Moderate keeps them.
- Proven on leo: `www.youtube.com` resolves to `restrictmoderate.youtube.com` on both servers; the Scorn videos return `ERROR`, learning videos `OK`. Homelab (.62) still gets normal YouTube.
- Firefox VPN, DNS layer: `vpn.mozilla.org` (token service, pref `browser.ipProtection.guardian.endpoint`) and `fastly-masque.net` (all 35 servers in Mozilla's `vpn-serverlist`) are in `[always]`. Covers a Firefox started before the policy.
- adguardhome-sync (NAS container, `cron: "*/10 * * * *"`) copies origin to replica every 10 minutes, not 4. It warns each run that versions differ (origin v1.0.0, replica v1.0.2) but syncs. The DNS script now writes the replica too, so both change within the minute. The NAS container is unchanged.
- Lesson: after `set_rules` the origin (Pi) answers `check_host` with old rules for some seconds; the replica is faster. Judge verdicts after about 15 s.

### Dec 14: kid PC alerts on ntfy and the Firefox guard (#86)
- Jesse, Dec 14: surface infractions on an ntfy channel set up for the purpose; keep the Firefox VPN off, with a background check if needed.
- ntfy (NAS container, deny-all): new topic `kidpcs`, new write-only user `pub-kidpcs` with one token (label `hawkins-kids-bazzite`). Additive; no other user or topic changed. Token: `local/secrets/ntfy-kidpcs.env` on homelab, `/etc/hawkins/ntfy.env` (root, 0600) on the PCs. Proven: publish 200 on `kidpcs`, 403 on read and on `household`.
- Homelab `kidpc-infractions` (2 min): AdGuard query log of both servers, blocked lookups of listed sites. `[block]` and services count the site itself (domain, www., m.); `[always]` counts any host. Grouped per kid, 60 min repeat limit.
- PC `hawkins-guard` (root, 1 min, `ansible/guard.yml`): restores `policies.json` from `/etc/hawkins/firefox-policies.json` if it differs; alerts on VPN state, enable count or Mozilla account sign-in in a kid's or guest's Firefox profile; alerts when Timekpr closes a game (Steam game names from the Steam journal and app manifests; other games unnamed). Unsent messages retry for 24 h.
- Proven on leo: a changed `policies.json` was restored and alerted; a fake guest profile with VPN state `active` alerted twice; all three messages arrived on ntfy (auditor token). Game-close alerts are proven by tests with the real Dec 14 log lines only.
- Lesson: DNS lookups are not visits. Bored Button pages looked up `www.facebook.com` (embedded buttons), and a fresh Firefox start looked up Juno's top sites. The alert says "blocked lookups".

### Dec 14: daily usage history, data before any cut in access (#89)
- Jesse, Dec 14: back a reduction of access with data, not gut feel. `admin/kidpc-usage-snapshot.py` saves each kid's day on homelab (`local/usage/`, never in git); timer 20:10 and 23:50; first run backfilled Dec 7 to 14.
- AdGuard's query log API stopped returning rows after part of the log (origin at 06:10 the same day, replica at Dec 13 07:53) although both servers keep 7 days and the files hold Dec 3 onward. The collector reads the log files over ssh (read only) and takes newer lookups, still in memory, from the API.
- Steam: a session runs from the first process Steam adds to a game to the last one it removes (journal). Steam's own play counters are per account, not per PC: kept in the file, not used in the report.
- Prism counts play seconds per instance (`totalTimePlayed`); the nightly difference gives Minecraft time.
- Found with it: Leo played Happy Wheels (totaljerkface.com, 24 min) and Ragdoll Playground (6 min) at 14:44 to 15:15, outside the game window, 9 minutes after taming.io was blocked. Both added to `[block]`. His System Settings visits (Dec 12, Dec 14) were the Sound page only.
- Lesson: admin `dig` tests from a kid PC land in the kid's DNS log and alerts. Record them in `local/usage/test-windows.txt`; prefer AdGuard's `check_host` API.

### Dec 14: kid PCs use AdGuard DNS only (#90)
- Found: a kid could save a personal network profile with any DNS server (polkit `settings.modify.own` = yes), and outside DNS and DNS over HTTPS by IP answered. No sign a kid used it.
- Fix at the gateway, not on the PCs: a kid cannot change it. `admin/unifi-kid-dns.py apply` makes USG LAN_IN rules 2010 (drop 53/853 from the kid PCs to routed addresses) and 2011 (drop all to 16 public DoH resolver IPs), with firewall groups named `hawkins ...`.
- The gateway is a USG-Pro-4. UniFi traffic rules (v2 API) were accepted by the controller but had no effect on it (tested 2 minutes). Consequence: the homelab-cmd "Kids - pause internet" traffic rule likely does nothing either. Not tested (it would cut the kids' internet).
- Proven on all three PCs: `dig @1.1.1.1`, `@8.8.8.8`, `@9.9.9.10` (UDP and TCP) time out; `https://1.1.1.1/dns-query` fails; AdGuard answers; Wikipedia, Steam, YouTube, Teams, Minecraft login load. Homelab not affected.
- Also Dec 14: awatcher 0.4.0 (built from source at tag v0.4.0, c32ca62, in a pinned Fedora 45 container; the releases have no attestations) reports the focused app and window title on Plasma 6.8 Wayland through its KWin script, plus idle. Basis for the credit system (`docs/credits-design.md`, M9).

### Dec 15: credit engine in observe mode (#93, #94, #96)
- `ansible/files/hawkins-credits.py` (root, every 30 s) keeps two meters per user: FUN (running games, focused YouTube and web game tabs) and PC TIME (active time). Base first, then the bank; daily max; sales; 2 min save grace once a day. In enforce mode it sets Timekpr's PlayTime left and time left from the ledger and replaces `hawkins-screentime`.
- `ansible/credits.yml` installs it and awatcher (user unit for every graphical session; tracked users only; port 20000+uid). The engine checks that the process on the port is the real awatcher binary. Fail closed: no genuine awatcher and an open browser count as FUN.
- `admin/kidpc-credits.py` is the parent side: status, award, day (sick, free), sale, push. Data in `local/credits/parents.json` (gitignored).
- Proven: unit tests (`bash ansible/tests/run.sh`); on all three PCs the engine runs, awatcher listens, `status` reads the meters, inputs push. Timekpr `--settimeleft = X` gives min(X, allowed hours left) (tested on guest).
- Not proven yet: counts against a real kid day (observe mode from Dec 15, compare with Timekpr and the usage snapshot); awatcher autostart at the next kid login.
- Known gaps: YouTube in the Steam overlay browser is not seen (it only runs with a game, which costs FUN anyway); web games are matched by tab title (aw-watcher-web gives URLs since Dec 18, not used yet).
- Gap found: no winter break in the calendar. Fixed the same day (next section).
- Decision (Jesse, Dec 15): the kids agree to the plan before anything is enforced on them. Until then `credits_mode` stays observe (no notices, no Timekpr changes for kids). `credits_enforce_users` enforces test accounts only (guest), and `hawkins-screentime` skips those users so the two never set the same game time.
- Decision (Jesse, Dec 17): the family agreed to the plan with one change: on school Wednesdays FUN starts at 14:15 (was 13:45; Jesse corrected 14:45 to 14:15 the same night). The switch to enforce mode waits for Jesse's date (#99).

### Dec 15: guest enforcement QA on juno (#93)
- Method: real logind session for guest (`systemd-run -p PAMName=login -p TTYPath=/dev/tty6`, `XDG_SESSION_TYPE=wayland`), Juno's own locked session untouched. Do not reuse this method: it left kmscon holding the display (see Dec 16). KWin got no display (`Failed to open drm device`), so no plasmashell and no notification service; Timekpr, awatcher and the engine worked.
- Proven: the engine set guest's Timekpr time left to the 4 h school cap; game time 0 outside the window; a stand-in game (`lutris-wrapper` argv) started outside the window was closed within 10 s; awatcher started by itself at login.
- Bug found (fail open): with no notification service, `notify-send` timed out; the timeout aborted the run before the ledger was saved, every 30 s. No counting, and the game was never closed. Fix: notify never waits or raises; notices go out after the ledger and public file are saved. Regression test reproduces it.

### Dec 16: Juno's screen showed a text console after the guest QA (my test method)
- Seen: Juno's monitor showed a text console. The PC had not rebooted. Juno's KWin had "no outputs" since Dec 15.
- Cause: the guest QA above. `systemd-run ... TTYPath=/dev/tty6` made logind start `kmsconvt@tty6`
  (Fedora 45 uses kmscon for text VTs). kmscon could not open tty6 (the guest session held it) but took DRM master
  on `/dev/dri/card1` and kept it after the guest session ended. That is also why the guest KWin got no display.
- Fix (juno, 17:27): `systemctl stop kmsconvt@tty6 kmsconvt@tty2`, stop the stale `user@1000`, restart
  `plasmalogin`. Autologin started Juno's desktop; KWin holds card1, DP-1 enabled. Leo and Ruby had no kmscon.
- Rule: never start a test session on a VT with `systemd-run TTYPath=`. Test in the kid's own session on the real
  screen, in a window Jesse gives. Check after any VT work: `sudo fuser -v /dev/dri/by-path/pci-*-card` must show only
  the kid's kwin_wayland and Xwayland (plus systemd and logind), never `kmscon`. The card number changes between
  boots (card1 before the Dec 17 reboot, card0 after), so use the by-path name.

### Dec 15: health alerts for the credit system (#94)
- `hawkins-guard` (root, every minute) checks the engine's public files. Older than 3 minutes with the PC up 5+ minutes: p4 "screen-time engine stopped" (once per 6 h). A user with an active session whose awatcher is down 3 minutes: restart it, p3 "activity watcher down" (once an hour per user). Fail closed meanwhile: games cost FUN, an open browser counts as FUN.
- Proven: awatcher starts by itself at a new login (guest on juno, Dec 15).

### Dec 15: FUN used up stops YouTube and web games (#98)
- `kidpc-webgames-dns.py` (every minute) reads each kid's public json. A kid the engine enforces with FUN 0 gets the `[block]` list and `[fun-empty]` (YouTube, googlevideo) as `$important` rules, and that PC leaves the YouTube Restricted Mode rewrite. Kids in observe mode, free days, stale files and PCs that do not answer: no extra block.
- Lesson: AdGuard answers a `$dnsrewrite` before any block, `$important` included (check_host on Dec 15 showed the rewrite winning for www.youtube.com). The PC must leave the rewrite.
- The engine flushes systemd-resolved on the PC every 2 minutes while an enforced user has no game time and a browser open, so cached answers do not outlive the block.
- Proven on juno (`--empty juno`, timer paused): 4 s after the write, www.youtube.com, youtube.com and googlevideo.com answered 0.0.0.0; Classroom resolved; Ruby kept Restricted Mode. Per PC, not per user: a guest on a kid's PC follows the kid.
- Guest QA, same day: FUN 200 s and a stand-in game gave notices at 5 and 1 min, "save now" at 0, and the game closed 2 min later (Timekpr), FUN and Timekpr game time 1:1.

### Dec 15: the kid's side, "My Screen Time" and asks (#95)
- `hawkins-mytime` (kid, kdialog): day kind, FUN left and hours, PC TIME, bank, sales, what the time went to; "Ask for more FUN" (2 a day). Kid wording, app names from desktop files and Steam manifests.
- An ask is a file in `/var/lib/hawkins-credits/asks` (1733: create only). The engine checks the owner, the daily limit and enforce mode, then posts to `kidpcs` with +15, +30 and No buttons (they write `kidpcs-ctl` with the `btn-kidpcs` token in `/etc/hawkins/ntfy-buttons.env`, root only). A failed send keeps the ask for the next run. "No" sends the kid a notice through the new `message` command.
- Hidden until the family agrees (Jesse, Dec 15): `credits_kid_ui: false` keeps the desktop launcher off; asks are ignored in observe mode. The start menu entry needs an image change: add it on switch day.
- Dec 17 (#137): the family agreed, so `credits_kid_ui: true`. The desktop icon was useless (Plasma shows no desktop icons for the kids). Now: `/usr/local/share/applications/hawkins-my-screen-time.desktop` (search finds it, no image change) and a taskbar pin by `hawkins-pin-launcher` (Plasma's evaluateScript when Plasma runs, the appletsrc file when not; append only). Observe mode: meters only, no Ask button.
- Decision (Jesse, Dec 17, #139): no stack of notifications; fatigue makes the system less effective. Cause: Timekpr's daemon sends a critical "0 seconds left" every TIMEKPR_FINAL_NOTIFICATION_TIME (3600 s) while time is 0, all night in the locked session; Plasma keeps critical pop-ups until clicked. Fix: the Timekpr client does not start for kids (`tasks/kid-quiet.yml`); the daemon still enforces (Ruby relocked 12 s after an unlock with the client paused). The credit engine is the one voice: game window and PC hours warnings at 15, 5, 1 min in every mode, FUN warnings in enforce mode, each key once a day, the closest level only, normal urgency. Also off for kids: KDE donation pop-up (kded donationmessage) and KDE Wallet (KDE Online Accounts prompted for it after autologin).
- Rule (Jesse, Dec 17, #145): a Steam id is never shown, anywhere. The engine writes `names` (`steam:N` and `app:steam_app_N` to the manifest title, else "Steam game N") into the public and day files; `top` drops a game's window when its process is counted. Every new screen or report uses `names` first.
- Proven on juno (guest enforced, Dec 15): the window showed guest's meters; an ask reached `kidpcs` with +15, +30 and No; the +15 button (same POST as the phone) put 15 min in the bank within one engine run; a kid cannot list the asks folder.

### Dec 15: evidence when a rule is broken (#113)
- Decision (Jesse, Dec 15): a screenshot only when a rule is broken, and the Family Screen Plan says so, so a dispute is about what to do next, not about what happened. No screenshots on a timer.
- Rule broken = `[always]` sites (gambling, proxy, VPN) from `kidpc-infractions`, a Firefox VPN or account signal, or a changed Firefox policy (guard). Not game sites outside game hours: the block did its job.
- `hawkins-evidence` (root): Spectacle in the user's session, only an active unlocked screen, one per 2 minutes, 30 a day, root 0600, 7 days. `@seat` picks whoever is at the screen (kid or guest). The file the kid's session writes is opened once with O_NOFOLLOW and checked by its descriptor.
- Mouse log: not needed. awatcher already records active or idle per second, and the engine logs what was focused every 30 s.

### Dec 15: weekly report (#100)
- The engine also saves each day per user to `/var/lib/hawkins-credits/days/<date>/<user>.json` (root, 60 days), with every item, not only the top 8. `admin/kidpc-weekly.py collect` copies the kids' days to `local/credits/days/` at 23:55, so a PC that is off on Sunday still counts.
- Sundays 18:00: the report goes to `kidpcs` (both parents): per kid FUN and PC per day, days a meter ran out, sick days, awards, top items, and learning or making apps nobody opened. It ends with up to 3 proposals (half PC TIME for the least used making categories, next Mon to Sun) and an Apply button for each. A tap sends `apply N`; `kidpc-ctl` runs only that stored proposal, once, within a week. Copy in `local/reports/`.
- Honest limit: PC TIME rarely runs out (Leo, sick day: 2:31 of 6:00 by 14:00), so PC sales steer little. The report says so when nobody ran out. What earns FUN is for the family meeting.

### Dec 15: wall display picture and server (#101)
- `admin/kidpc-wall.py` renders one 1072x1448 gray PNG for the Kindle every 5 minutes (homelab timer). A pinned Caddy container serves it plus `api/display` on port 8091, to the Kindle's address only. Details and setup: `docs/wall-display.md`.
- Decision: no Terminus server. The TRMNL Kindle client calls only `GET /api/display` (read in its script, Dec 15), so two static files replace a Ruby app, Postgres and an account.
- Waiting on Jesse: the Kindle jailbreak (physical), one firewall rule on homelab (outside this project), and approval for weather (sends the home location to a weather service) and the calendar link.
- Dec 15 evening: weather (Open-Meteo) and the family calendar added, both approved by Jesse. The iCal link is a secret in `local/secrets/`; the calendar libraries are pinned in a venv (`admin/wall/requirements.txt`).

### Dec 15: parent commands from the phone (#96)
- Topic `kidpcs-ctl` on the NAS ntfy, read by `admin/kidpc-ctl.py` on homelab (user service). It calls `kidpc-credits.py` (award, sick, free, offday, school, clear, status) and replies on `kidpcs`.
- Not the homelab `cmd` topic: writing to `cmd` can restart containers; Angela gets write on `kidpcs-ctl` only.
- ntfy users (additive): `ctl-kidpcs` (read `kidpcs-ctl`, write `kidpcs`), `btn-kidpcs` (write `kidpcs-ctl`, for buttons in alerts, used by #95). Angela: read-write `kidpcs-ctl`.
- Safety: same rules as homelab-cmd. Commands older than 10 minutes are ignored, each message runs once, text never reaches a shell, kid names and minutes are checked. ntfy does not say who sent a message, so awards show no "from".

### Dec 15: one calendar per school (#97)
- Jesse: all three kids go to the same school this year; next year the older kids change school. So: one calendar file per school and a `kid: school` map, both in `local/calendars/` (gitignored: the school and its dates would tell the public repo where the kids go). Format and examples: `ansible/calendars.example/`.
- One parser, `ansible/filter_plugins/school_calendar.py`, used by Timekpr (`timekpr_schedule: "{{ kid | kid_school_schedule }}"`, per PC), the web game DNS timer, the credit push (each PC gets its kid's off days) and the usage snapshot.
- Fail safe: no map, no school or no file for a kid gives every weekday as a school day (stricter) and a warning. A calendar file with a typo stops the run with the line number, so a break is never dropped quietly.
- 2026-27 entered from the district PDF (copy in `local/calendars/`). Mar 19 is off unless it becomes a snow make-up day; Jun 15-17 are summer unless 2+ snow days. Summer runs to Aug 31: add the 2027-28 calendars before then.
- Snow days and other surprise closures: `kidpc-credits.py day all DATE offday NOTE`. Sick days: `day KID DATE sick`.
- Days a parent sets (CLI or phone) also drive the Timekpr schedule, the web game DNS windows and the usage report: sick, offday and free use the out-of-school set, school forces the in-school set. A day set for today re-runs `kidpc-schedule.service` at once. Lesson (Dec 15): a by-hand `-e timekpr_schedule=out_of_school` for Leo's sick day was undone by the next full `timekpr.yml` run; a parent day survives every run.

### Dec 19: repo docs, CI checks and releases (#16, #17)

- New: README, `docs/architecture.md`, `docs/ai-workflow.md`, `docs/dependencies.md` (with the review
  calendar), `SECURITY.md`, `CHANGELOG.md`, issue and PR templates, `.github/workflows/checks.yml`.
- CI checks run the offline tests, shellcheck, yamllint (strict), Ansible syntax, the menu check and a
  gitleaks scan of the full history on every PR. All tools pinned. The image build now runs for `main`
  only, so release tags never build (a tag build could have published an old commit).
- Releases: tags v0.0.1 to v1.0.1 on the merge commits that close each phase (see `CHANGELOG.md`).
- Lesson: yamllint found five Ansible task names cut at ` #` (YAML reads it as a comment). Quote a
  task name that holds ` #`.
- Lesson: shellcheck found a pipefail race in `tests/run.sh` (`echo | grep -q`); use `<<<`.
- Lesson: the first CI run failed where homelab passed: runners use UTC, and the test-window times
  carry no zone. Production runs on house time, so `tests/run.sh` now sets `TZ=America/Los_Angeles`.
- Lesson: the second CI run found a test that passed only for uid 1000 (homelab's jesse): kill counts
  were keyed by a literal 1000 where the test meant "this user". Fixed; CI now runs the tests as uid 1001.
- The test job runs in a `fedora:45` container with Fedora packages: same Python, ansible-core and font
  paths as homelab. Ubuntu runners lacked the Fedora font paths the wall display uses.
- Near miss, Dec 19 09:04 UTC: creating the 7 release tags started 6 image builds. A tag push runs the
  workflow file of the tagged commit, and the old commits still had the build trigger without the `main`
  filter. Seen within a minute; all 6 runs cancelled during job setup (no run reached the build and push
  step). Proven safe: `:latest` was created 09:02:36 UTC by the 1.0.1 main build, before the tags.
  Rule: tag only commits that carry `branches: [main]` in build.yml (6c955a5 and later), or cancel at once.
- Proven: gitleaks v8.30.1 over the full history, no leaks. Every Mermaid diagram renders
  (mermaid-cli 12.0.1).

### Dec 19: bootloader-update.service failed at every boot (#133)

- Since install (Nov 30), `bootloader-update.service` failed at each boot on all 3 PCs: Secure Boot is on, and
  the firmware db lacks the Microsoft UEFI CA 2023 certificate. bootupd 0.3.2 then refuses any update, even when
  there is nothing to update. Upstream calls this intended and suggests masking the unit (coreos/bootupd#1186).
- Facts read on the PCs: HP ProDesk 600 G3 SFF, BIOS P07 02.47; db holds the HP 2013 DB key, Windows PCA 2011
  and UEFI CA 2011; KEK holds HP 2013 and Microsoft KEK CA 2011. `bootupctl status`: EFI component
  (grub2 2.12-83.fc45, shim 16.1-7) at latest version. GRUB already uses the static config ("Generated by bootupd").
- fwupd offers no db update: the LVFS paused db updates on HP after test units bricked (suspected SureStart).
  HP's newest P07 BIOS, 02.51 (Aug 12, 2024, Critical, PixieFail CVE fixes), does not mention the 2023 CA.
- Fix: drop-in `50-hawkins-skip-when-current.conf` adds `ExecCondition=bootloader-update-pending`. The unit is
  skipped while bootupd reports every component at the latest version. With an update pending, or any error,
  it runs and fails loudly again. Better than masking: the alarm returns exactly when it matters.
- Risk that stays: when Fedora ships a shim signed only with the 2023 CA, these PCs cannot take it. The
  installed shim keeps booting (firmware does not check certificate expiry). Watch `systemctl --failed`.
- Jesse: update the BIOS to 02.51 (security fixes; separate from this issue).

### Dec 18: Ctrl+Alt+T came back after a reboot (#155)

- The 23:10 check found Konsole's Ctrl+Alt+T active again on all 3 PCs after the night reboots. A real
  key press in the 20 s before Timekpr locks the session opened Konsole on Leo and Ruby (screenshot).
- Cause, from the source (kglobalacceld 6.8.4, `GlobalShortcutsRegistry::loadSettings`,
  `detectAppsWithShortcuts`): at every login the shortcut service registers apps whose desktop files carry
  `X-KDE-Shortcuts`, from `/usr/share/kglobalaccel/` and from the app index (sycoca). Whether the index
  holds the kid's hidden copy or the system file depends on when it is rebuilt at login, so per-user files
  gave a pass, then a fail. A live `unregister` and `_launch=none` in kglobalshortcutsrc do not last either:
  the service rewrites that file and dropped the entry.
- Fix: the image removes `X-KDE-Shortcuts` from Konsole's two system desktop files
  (`files/scripts/konsole-no-shortcut.sh`). No path has a default any more. Konsole stays installed; an
  admin can set a shortcut in System Settings. `kid-desktop.yml` only drops a key that is still active.
- Lesson: an apostrophe in a shell comment broke an Ansible task twice in one day. New test
  `tests/test_task_args.py` (in `run.sh`) runs every shell/command task through the Ansible argument splitter.
- Lesson: test a shortcut with a real key press in an unlocked session; the registry state alone misled.

### Dec 18: dummy display plugs (#175)

- Jesse plugged an HDMI dummy plug into each PC (Dec 18, 22:48): a display for remote desktop (KRdp,
  #29) and screenshots when the monitor is off. The plug reports EDID `TCT 624 0 22 2018 0`, 1920x1080
  preferred (up to 3840x2160).
- Problem seen at once: KWin's default for a new set of displays is an extended desktop. Ruby got the plug as a
  second screen to the right of her monitor: the mouse, new windows, games and on-screen messages could go
  where nobody sees them.
- Fix (`display.yml`, `files/hawkins-dummy-display.py`): KWin keeps one layout per set of connected
  displays in each user's `~/.config/kwinoutputconfig.json` (the login screen has its own in
  `/var/lib/plasmalogin`). At boot, before the login screen, a root script writes for every monitor the PC
  has seen: "monitor + plug" = monitor main (priority 1) at 0,0, plug off. Exactly what KWin writes for
  `kscreen-doctor output.HDMI-A-2.disable` (taken from Ruby). "Plug alone" stays KWin's default (on). Users
  who never logged in (guest) get the file too. Template of the plug's entry: `files/dummy-display-template.json`.
- Proven on Ruby: after the boot only her monitor is on (1920x1200 screenshot), plug disabled. Monitor
  unplugged (simulated: `echo off > /sys/class/drm/card1-DP-1/status`): the plug takes the desktop
  (screenshot 1920x1080 works). Monitor back (`echo detect`): monitor main, plug off again, by itself.
  Login screen (session ended on purpose): on the monitor, plug off. Second script run: nothing to change.
- Juno: her monitor was not connected tonight, so the plug carries her desktop (as designed). Leo: neither
  the monitor nor the plug shows as connected (no connector at all): check the plug and the cable.
- Not seen yet: a full-screen game while the monitor drops and returns (KWin moves windows to the display
  that is left); the first morning with the plugs.

### Dec 18: night reboot check (Jesse: "watch the screen")

- All 3 PCs rebooted at 22:19 into image 45.20261217 (staged by the 22:00 uupd), SSH back in about 30 s.
  The kid autologins, and Timekpr locks the session about 20 s later (outside PC hours). Ruby's lock
  screen: her wallpaper, clock, nothing else.
- Juno's desktop showed "Donate to KDE". Cause: kded6 (KF 6.33) reads `kded5rc`, not `kded6rc`, so the
  Dec 17 setting (#139) did nothing. Fixed in `tasks/kid-quiet.yml`; applied to all 3 (second run
  changed=0); after a second reboot the module is not loaded on Juno.
- Leo's and Juno's PCs saw no monitor after a reboot (no connected connector, KWin cannot take a
  screenshot); Ruby's did. Built-in Intel graphics only on all 3 (the DRM card number differs). Likely the
  monitors' deep sleep. Seen Dec 18 morning: Leo's screen woke from a mouse move after the night reboot.
- ActivityWatch after the reboot: awatcher and the port 5600 socket active for each kid; Firefox started
  behind the lock screen on Ruby and Juno installed aw-watcher-web and sent events within seconds.
- Lesson: a Firefox stopped with SIGTERM is an unclean quit. Its next start restores the tabs (Leo saw the
  test page at 19:18). Test with `about:blank`, not a real page.

### Dec 18: Firefox tab addresses for ActivityWatch (#94)

- aw-watcher-web 0.6.1 is force-installed by the Firefox policy (private windows too). The policy's managed
  storage (`consentOfflineDataCollection: true`) skips its consent page: the parents consent.
- It sends only to 127.0.0.1:5600 (fixed in 0.6.1). Upstream PR ActivityWatch/aw-watcher-web#277 adds a port
  setting, not merged yet. Our awatcher keeps one port per user (20000+uid), so `credits.yml` adds a kid-only
  user socket on 5600 (`hawkins-aw-web.socket`, `ConditionUser=<kid>`) that `systemd-socket-proxyd` forwards
  to the kid's awatcher. The engine and its port check do not change.
- Decision (Jesse, Dec 18): install now. While the kid is logged in, a guest's (or jesse's) Firefox also sends
  to that port, so the kid's `aw-watcher-web-firefox_<pc>` bucket can hold some guest browsing until the port
  setting ships. Guests are rare. Reports that join tab data with the kid's focused-window and not-idle data
  drop most of it.
- Proven on Leo (Firefox started behind the lock screen): the extension installed, no consent page, events with
  URL, title and private flag in the kid's awatcher; no PC or FUN time used. All 3 PCs: port 5600 answers with
  the kid's awatcher; credits.yml and firefox-policy.yml second runs changed=0.
- Not used by the engine yet (it still matches tab titles).
- Weekly report: a "Websites" line per kid (top 5 sites, minutes while Firefox was the kid's focused window and
  the kid was not idle; ActivityWatch query on the PC). `collect` saves `local/credits/web/<kid>/<date>.json`
  from the install day on. Leo checked live (Dec 18: the behind-the-lock test counts 0, as it should).

### Dec 18: Konsole hidden from kids; Minecraft pin for Leo (Jesse)

- Kid menu search listed Konsole (the menu itself never did) and its "Global Shortcuts" (open a window or tab).
  Fix, off the shelf: a copy of the desktop file in `~/.local/share/applications` with `NoDisplay=true` and
  no `X-KDE-Shortcuts` (`kid_hidden_apps`); the search plugin `krunner_keys` off; the running shortcut
  service unregisters the app's shortcuts (Ctrl+Alt+T). Konsole stays installed.
- Lesson: KDE's app cache (sycoca) notices changes by folder time only. A rewritten file in an existing folder
  is not seen until the folder is touched. `kbuildsycoca6` run through runuser exits 255 without a word.
- Seen on Leo's screen: "konsole" finds only the Default Applications settings page; Ctrl+Alt+T opens nothing
  (before: Konsole). All 3 PCs: no Konsole shortcut component left. After the next login: not yet seen.
- Leo got the Minecraft taskbar pin Ruby and Juno have (Jesse), one-off through Plasma's script API.
- credits-design.md: Wednesday FUN starts at 14:15 (the config already did).

### Dec 18: kid menu search offers no installs and no commands (#138)

- Plasma's menu search uses KRunner plugins. Off for kids and guest (`kid_search_off`, kid-desktop.yml,
  krunnerrc `[Plugins] <id>Enabled=false`, applied live with `--notify`): bazaarrunner (krunner-bazaar 1.4.0
  "Install X"), krunner_appstream (Discover), krunner_shell ("Run <command>"), krunner_konsoleprofiles,
  krunner-yafti (Bazzite Portal).
- Flatpak installs need wheel (Bazzite polkit rule) or an admin password; kids are not in wheel.
- Seen in Ruby's session: search finds her apps, no installs, no "Run". The Konsole app still shows in search.

### Dec 18: one tool for real-screen tests (#134)

- `admin/kidpc-input.py PC start|stop|wake|unlock|type|key|click|shot|lock`. ydotoold runs as a root unit with
  a 0600 socket (stops itself after 1 h); text is sent as explicit key presses with Shift, because
  `ydotool type` drops Shift; key presses go over stdin, so sudo logs only `sh -s`; the kid's password comes
  from local/secrets and is never printed.
- Proven on Leo: unlock, menu search "notepad", Enter opened KWrite, a click on "New File" landed, typed
  "Hello from Dad's test! 1+1=2 (ok?)" arrived exactly. As `leo` the socket gives "Permission denied"; after
  `stop` the unit is inactive and the socket is gone.

### Dec 18: a closed game says why (#136)

- Timekpr closes a game launched outside FUN hours (or with no FUN left) within a second or two, between two
  engine runs. Its log is the only trace: `killing 3 PT processes for uid "1000"`. The engine reads the new
  lines of /var/log/timekpr.log each run (offset in /var/lib/hawkins-credits/timekpr-log.json) and shows a
  center message, at most once a minute: "Games are closed now. FUN starts at 4:15 PM", "Games are closed
  for today" or "No FUN left today". All modes: it explains a close that really happened.
- Proven on Leo's screen (Stardew Valley at 08:02): closed at 08:02:44, message at 08:03:00.
### Dec 18: kid desktop tidy-up (#155)

- Decision (Jesse, Dec 18): Bazzite Portal, Bazaar and Konsole are not pinned on the kids' taskbars and not
  in their start menu Favorites (`kid_desktop_drop`). Lock screen and login screen show the kid's own
  desktop wallpaper, not the gold default.
- How: `tasks/kid-desktop.yml` and `files/hawkins-kid-desktop.py`. Pins through Plasma scripting
  (evaluateScript), Favorites through the activity manager (UnlinkResourceFromActivity); the start menu
  caches Favorites, so plasmashell restarts when they change. Lock screen: kscreenlockerrc. Login screen:
  /etc/plasmalogin.conf (Plasma Login; default image /usr/share/backgrounds/default.jxl).
- Lesson: `ydotool type` drops Shift on these PCs ('abcXYZ!7' arrived as 'abcxyz17'). Send explicit
  Shift key presses. The lock screen's auth worker starts a few seconds after the screen wakes: typing
  earlier is lost ("Worker not ready yet").
- Lesson: PC TIME counts only focused, non-AFK time from awatcher, so an unlocked idle screen costs nothing.

### Dec 18: chores earn FUN (#167)
- Decision (Jesse, Dec 18): kids tick chores in TidyQuest; a parent approves on the phone; 1 coin = 1 FUN minute. Coins stay in TidyQuest for big rewards. The Bazzite caps (bank 3 h, FUN max) are the limits, so chore values are set in TidyQuest under them.
- Design: no TidyQuest patch. TidyQuest strict mode makes a child tick `pending`. `admin/kidpc-tidyquest.py` (user service `kidpc-tidyquest.service`, polls every 20 s) reads TidyQuest's admin API through caddy-nas (`http://10.42.67.244:8081`, Host header `tidyquest.thehawkins.us`, no Authentik) as the TidyQuest admin account `bridge` (`local/secrets/tidyquest.env`).
- ntfy on `kidpcs`: "Juno did: Put away backpack" with room, minutes and Approve / Reject buttons. Up to 10 per kid per 5 min as single messages; more go into one digest with Approve all / Reject all. A handled message is replaced (same sequence id) with the result.
- Buttons send `tq approve IDS` / `tq reject IDS` to `kidpcs-ctl`. TidyQuest approve pays the coins; reject deletes the tick, so the box un-ticks.
- The award follows what TidyQuest says, not the button: any tick that goes pending to approved (button or the TidyQuest app) is awarded once (`award --id tq-<id>`). The kid sees "+N minutes of FUN" (existing award notice). A rejected tick sends the kid a notice that stays until clicked (`message --sticky`, critical urgency).
- Fail safe: a TidyQuest or ntfy error never counts as a rejection; the item stays tracked. TidyQuest unreachable 15 min: one p4 alert. Strict mode off: one p4 alert (ticks would pay coins unchecked and earn no FUN).
- Proven Dec 18 on leo, ruby and juno: tick, ntfy buttons through the real topic, approve, reject, digest, approval in the app, screenshots of both notices (the rejection stayed until clicked with the mouse). Test FUN and test chores removed afterwards.
- Lessons: TidyQuest login is rate limited to 20 per 15 min per IP, so the bridge keeps its token. A parent who ticks on a kid's behalf creates an approved tick at once; that earns no FUN (use `award`). Kid chores must use assignment mode "first" (shared ticks merge in TidyQuest's history); the message warns when a chore is shared.
- Kid access (Jesse, Dec 18): front Caddy on homelab has an inner `@kids remote_ip 10.42.67.20 10.42.67.21 10.42.67.22` handle for `tidyquest.thehawkins.us` that skips Authentik (same as `music`). Everyone else still gets Authentik. TidyQuest's own login applies. Self-registration is off in TidyQuest: with Authentik gone, anyone on a kid PC could create a `member` account that ticks chores for a kid without approval (shown by a test account, deleted). Proven by an HTTP request from each kid PC (200). Open: a kid menu entry for TidyQuest, and the chore list with coin values.

### Dec 18: go-live (#99)

- Decision (Jesse, Dec 18): the full system goes live: `credits_mode: enforce` for all three kids. The engine
  sets Timekpr's game time and time left from the FUN and PC TIME meters, sends every warning, and takes
  asks. hawkins-screentime is off (credits.yml stops it; timekpr.yml no longer starts it, #157).
  Penalties stay off.

### Dec 18: warnings kids can read (#154)

- Text: "N mins until this computer locks" (PC hours, PC TIME), "N mins until the FUN and GAMES stop"
  (FUN, game window), "2 mins to save your game". Jesse chose the words for little kids.
- 15 min: popup for 10 s. 5 min, 1 min and save: Plasma on-screen message (OSD) in the middle of the screen,
  with a shading ramp on both sides. Plasma hides an OSD 1.8 s after the last send (hard-coded in QML), so
  the engine sends it again every 1.2 s: 2 sends (about 3 s) for 5 and 1 min, 4 sends for save.
- Plasma has no setting for the OSD position. A KWin script (`ansible/files/kwin-osd-center`) moves every OSD
  to the middle of its screen. Installed in /usr/local/share/kwin/scripts, enabled per kid in kwinrc.
### Dec 18: warnings over full-screen games (#152)

- Plasma turns on Do Not Disturb when a window is full screen (plasmanotifyrc [DoNotDisturb]
  WhenFullscreen, default true). Every engine warning was hidden during a full-screen game.
- kid-quiet.yml sets it to false and restarts plasmashell when it changes. plasmashell reads the key at
  start only (`kwriteconfig6 --notify` did not help).
- Proven on Leo with Stardew Valley full screen: the popup shows over the game.

### Dec 17: nightly maintenance window (#150)
- Decision (Jesse, Dec 17): a standard maintenance window 22:00 to 23:00, every day.
- Found: no regular reboot. uupd ran at 04:00 and only staged. Juno ran 11 days and Ruby 14 days on old images.
- `ansible/maintenance.yml`: uupd.timer drop-in at 22:00; `hawkins-maintenance-reboot.timer` at 22:50 (Persistent=false: no catch-up reboot at power-on). `ExecCondition` skips the night when held (`/run/hawkins-hold-reboot`), when uupd still runs, or when a seat0 session is unlocked.
- Proven on leo: each skip path; one reboot through the service (back in about a minute, same image, Flatpaks intact).
- Lesson: a oneshot service is `activating` while it runs, and `systemctl is-active` says no. The first check missed a running uupd and leo rebooted mid-update (harmless: uupd was killed, nothing half-applied). Check `ActiveState` instead.
- Lesson: uupd.timer is Persistent. Moving OnCalendar to a time already past today starts one update at once.
