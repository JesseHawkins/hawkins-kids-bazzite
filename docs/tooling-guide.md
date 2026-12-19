# Tooling guide: what to run for what

Short list of the tools in this project and when to use each. Run everything from the repo root on
homelab, as `jesse`. Details and decisions: `docs/plan.md`. Open work: GitHub issues.

PCs: `kidpc-juno` (.20), `kidpc-leo` (.21), `kidpc-ruby` (.22). Kids: juno, leo, ruby.

## 1. See what the kids did

| Question | Command |
| --- | --- |
| Today's PC time, game time, Steam sessions | `bash admin/kidpc-usage.sh` (or add `kidpc-ruby`) |
| Which sites, who, how long (last 24 h) | `python3 admin/kidpc-web-report.py` |
| What a kid tried that was blocked, live | ntfy topic `kidpcs` (below) |
| Same, one kid, longer, more rows | `python3 admin/kidpc-web-report.py --kid ruby --hours 72 --top 60` |
| Day by day, weeks back: PC, web, YouTube, games, blocked, Settings pages | `python3 admin/kidpc-usage-snapshot.py report --days 14` (add `--kid leo`) |

- Web report sources: both AdGuard servers (DNS) and each kid's Firefox history (real time on page).
  AdGuard keeps 7 days at most. If it prints `WARNING ... log only reaches back`, run it again.
- Blind spots: private windows, cleared history, apps other than Firefox. Steam and Minecraft time
  come from `kidpc-usage.sh`, not the web report.
- Its sections: block-list hits, ask-list hits, "looks like a game, not listed", other sites.

### Usage history (data before any change in access, #89)

- Timer `kidpc-usage-snapshot` (20:10 and 23:50) saves one file per kid per day in `local/usage/<kid>/`
  (gitignored, mode 700). It keeps what AdGuard drops after 7 days. Backfill: `collect --days 8`.
- Day file: every DNS lookup (both servers, read from the query log files over `ssh dns` and `ssh nas`,
  read only), Firefox visits and time on page, KDE app launches and Settings pages, Steam game
  sessions (journal), Minecraft launches, Timekpr kills, and play counters (Timekpr, Prism, Steam).
- Report columns: `pc` Timekpr PC time (nightly runs only); `web` Firefox time on page; `web-in` and
  `web-out` inside and outside the game window; `steam` game process time (a game left open counts);
  `mcraft` Prism play time from the counter difference of two nightly runs; `blocked` listed sites
  AdGuard blocked (lookups, not visits; ads and trackers not counted).
- Admin tests from a kid PC look like the kid. Add the window to `local/usage/test-windows.txt`
  (`kid start end note`); the report leaves those lookups out. Better: test with AdGuard's
  `check_host` API, not `dig` on the kid PC.
- Focus time (which window was in front, idle) comes from awatcher (credit engine, #94); Firefox tab
  addresses from aw-watcher-web feed the weekly report's "Websites" line (Dec 18).

### Alerts on the phone (ntfy topic `kidpcs`, #86)

Subscribe to `kidpcs` in the ntfy app (server `https://ntfy.thehawkins.us`, your `jesse` login).
Publisher: write-only user `pub-kidpcs`; token in `local/secrets/ntfy-kidpcs.env` (gitignored).

| Alert | From | Priority |
| --- | --- | --- |
| A kid's PC looked up a blocked site: casino, proxy, VPN, ... (all hours) | homelab `kidpc-infractions` timer, 2 min | 4 |
| Same, a web game or feed outside game time | same | 3 |
| Firefox VPN turned on, VPN state changed, or Mozilla account signed in | PC `hawkins-guard` timer, 1 min | 4 |
| Firefox policy file changed or missing (the guard restores it) | same | 4 |
| Timekpr closed a game within 3 min of its start (outside game time) | same | 3 |
| Timekpr closed a game at the end of game time | same | 2 |

- One message per kid per run. A site repeats for a kid after 60 min at the earliest.
- A blocked lookup can come from a page that embeds the site (a Facebook button, for example).
- Preview without posting: `python3 admin/kidpc-infractions.py --dry-run --since-min 120`.
- Guard on a PC: `ssh jesse@kidpc-leo 'sudo journalctl -u hawkins-guard --since today -o cat'`.
- Install the guard: `cd ansible && ansible-playbook firefox-policy.yml && ansible-playbook guard.yml`.

### Fun credits: meters, awards, sick days, sales (M9, `docs/credits-design.md`)

| Job | Command |
| --- | --- |
| Meters of every kid now (FUN left, PC left, bank, what they spent it on) | `python3 admin/kidpc-credits.py status` |
| All three PCs side by side: image, scripts, config, timers, leftovers from tests (`!` marks a difference) | `python3 admin/kidpc-state.py` |
| Drive a kid's real screen for a test: wake, unlock with the kid's password, keys, typing, clicks, screenshots, lock | `python3 admin/kidpc-input.py` (run with no arguments for help; `stop PC` when done) |
| Give FUN (goes to the bank; the daily max still holds) | `python3 admin/kidpc-credits.py award leo 30 Room cleaned --by Dad` |
| Sick day (weekend rules for one kid), free day, force school | `python3 admin/kidpc-credits.py day ruby today sick` (`free`, `school`, `offday`, `clear`; `all` for every kid) |
| Sale for a week | `python3 admin/kidpc-credits.py sale --meter pc --rate 0.5 --match app=krita Story and drawing` |
| Mode: observe (count only) or enforce | `credits_mode` in `ansible/group_vars/kidpcs.yml`, then `ansible-playbook credits.yml` |

Chores (#167): kids tick chores in TidyQuest; the parents get "Juno did: Put away backpack" on `kidpcs` with
Approve and Reject buttons. Approve adds FUN (1 coin = 1 minute); reject un-ticks it and the kid gets a notice that stays
until clicked. Service: `kidpc-tidyquest.service` (user unit, copy from `admin/systemd/`, `systemctl --user enable --now`).
Status: `python3 admin/kidpc-tidyquest.py status`. One pass: `python3 admin/kidpc-tidyquest.py poll`.
Config: `local/secrets/tidyquest.env` (TQ_URL, TQ_HOST, TQ_USER, TQ_PASS; TidyQuest admin account `bridge`).
Set chore values in TidyQuest (task coins). Keep kid chores in assignment mode "first".

Every change is pushed to the PCs at once; the `kidpc-credits.timer` pushes every 5 minutes so a PC
that was off catches up. Breaks and holidays come from each kid's school calendar (`local/calendars/`). On each PC the
engine logs every 30 s to `/var/lib/hawkins-credits/log/<date>.jsonl` (root, 14 days).

From the phone (#96): in the ntfy app, subscribe to topic `kidpcs-ctl` and type a command. The reply
arrives on `kidpcs` within seconds. Jesse and Angela can write to it.

| Type | Does |
| --- | --- |
| `status` | FUN left, PC left and bank of every kid |
| `+30 leo` or `award leo 30 Room cleaned` | FUN to the bank (`all` for every kid) |
| `sick leo` / `sick leo tomorrow` | sick day (no-school rules) |
| `free all`, `offday all 2027-01-05`, `school ruby`, `clear leo` | other day kinds; `offday all` for a snow day |
| `no leo` / `no leo after dinner` | answer a kid's ask with no (the kid gets a notice) |
| `apply 2` | start sale 2 from the weekly report (`admin/kidpc-weekly.py report` prints it any day) |
| `tq approve 12` / `tq reject 12` | a TidyQuest chore tick (the chore message buttons send this, #167) |
| `help` | the list |

Listener: `admin/kidpc-ctl.py` (user unit `kidpc-ctl.service`, installed by `kidpc-schedule-timer.sh`).
Test without the phone: `python3 admin/kidpc-ctl.py dry sick leo` (parse only) or `run TEXT` (runs it).
Token file: `local/secrets/ntfy-kidpcs-ctl.env` (users `ctl-kidpcs` and `btn-kidpcs` on the NAS ntfy).

## 2. Tune the web block list (games, doom scrolling, gambling)

1. Run the web report. Read "LOOKS LIKE A GAME, NOT LISTED".
2. Edit `admin/webgames-blocklist.txt`. One entry per line. Sections:
   - `[block]` domains, `[block-services]` AdGuard service IDs: blocked outside the game window.
   - `[always]` domains, `[always-services]` AdGuard service IDs: blocked at all hours.
   - `[ask]`: not blocked; you decide. Discord and streaming video are listed there.
   Service IDs (`tiktok`, `instagram`, `netflix`, ...) use AdGuard's own domain lists. All IDs:
   AdGuard UI, Filters, Blocked services.
3. Commit to `main`. The homelab timer `kidpc-webgames` (every minute) reads the list from the repo
   clone and writes one managed section ("SECTION 4", `! BEGIN hawkins-webgames`) at the end of the
   AdGuard custom rules on the origin (.250), then on the replica (.251), for the three kid PCs only.
   Both change within the minute. Your other rules are untouched.
4. Check it: `python3 admin/kidpc-webgames-dns.py --status` (windows, section state on both
   servers, AdGuard's verdict for a game, TikTok, a casino, YouTube and ClassLink per kid).
   Preview another time: `python3 admin/kidpc-webgames-dns.py --dry-run --at "2026-12-14 16:20"`.
   FUN used up (#98): enforced kids with FUN 0 also lose `[fun-empty]` (YouTube). Test or force it for
   one minute: `python3 admin/kidpc-webgames-dns.py --empty juno` (the next timer run puts it back).
5. Turn it off: `systemctl --user disable --now kidpc-webgames.timer`, then delete the section
   between `! BEGIN hawkins-webgames` and `! END hawkins-webgames` in the AdGuard UI.

YouTube is not blocked by DNS. It runs in Restricted Mode on the kid PCs at all hours (`[youtube-restricted]`:
`moderate` or `strict`; strict also hides many learning videos). Firefox blocks YouTube Shorts at all hours (`ansible/firefox-policy.yml`):
Shorts addresses do not load, and uBlock Origin hides every Shorts link and the Shorts player.
Regular videos play. Kids cannot add Firefox extensions. Apply after a change:
`cd ansible && ansible-playbook firefox-policy.yml` (Firefox picks it up at its next start).

## 3. Change PC hours or game hours, and reprint the wall chart

1. Edit `timekpr_schedule_sets` in `ansible/group_vars/kidpcs.yml`.
   `hours` = when the PC works. `game` = when games work. Format `HHMM-HHMM`. Two sets:
   `in_school` and `out_of_school`.
2. Test: `bash ansible/tests/run.sh`
3. Dry run, then apply:
   ```
   cd ansible
   ansible-playbook timekpr.yml --check -l kidpc-leo
   ansible-playbook timekpr.yml
   ```
   A second run must show `changed=0`.
4. Chart for the wall:
   ```
   python3 admin/make-schedule-sheet.py
   google-chrome --headless --no-pdf-header-footer --print-to-pdf=docs/house-schedule.pdf docs/house-schedule.html
   ```
   Print `docs/house-schedule.pdf` (B&W, letter landscape, one page).
5. Commit the yml, html and pdf in one PR.

School breaks and holidays (#97): one calendar file per school in `local/calendars/<school>.txt`
(lines like `out of school: 2026-12-19 to 2027-01-03   # winter break`), and `local/calendars/kids.txt`
says which school each kid goes to (`leo: elementary`). The folder is gitignored; the format is in
`ansible/calendars.example/`. A kid changes school: edit one line in `kids.txt`. A new school year:
add its lines to the school's file. A snow day: `python3 admin/kidpc-credits.py day all today offday snow day`.
Check: `python3 -I ansible/tests/test_school_calendar.py` parses the real files, and
`python3 admin/kidpc-credits.py status` shows each kid's school and next day off. A timer on homelab applies the calendar daily at 00:10, and the
web game DNS timer follows the same windows (`bash admin/kidpc-schedule-timer.sh install|remove`
installs both). Force a set by hand:
`ansible-playbook timekpr.yml -e timekpr_schedule=out_of_school`.
Game windows are enforced to the minute by `hawkins-screentime` on each PC (every minute).

The Kindle wall display updates itself every 5 minutes from the same meters and calendars. Setup, preview and fixes: `docs/wall-display.md`.

## 4. Review and fix the start menu (names, duplicates, folders)

1. List it: `python3 catalog/list_menu.py` (menu order, plus duplicate menu names, apps, Flathub ids).
2. Edit `catalog/software.yml`: `name` is what the kid sees, `app` is the real program,
   `description` and `difficulty` help sorting. Anything not placed lands in the `More` folder.
3. Generate: `python3 catalog/gen_menu.py` (check only: `--check`). Commit the generated files under
   `files/system/` with the yml.
4. PR. The image builds. After the merge build is green:
   `bash admin/kidpc-sync.sh kidpc-leo`, check leo's menu, then `bash admin/kidpc-sync.sh`.
5. Check what is really on a PC, not just the catalog: look for entries in "More" or "System
   Administration" that should not be there.

## 5. Push a new image to the PCs

| Task | Command |
| --- | --- |
| Update all PCs to the latest build (reboots if needed) | `bash admin/kidpc-sync.sh` (or one PC: `... kidpc-leo`) |
| First move from stock Bazzite to the custom image | `bash admin/kidpc-rebase.sh` |
| Wake PCs (Wake on LAN) | `bash admin/kidpc-wake.sh` |

Nightly maintenance window, 22:00 to 23:00 every day (`ansible/maintenance.yml`, #150): uupd downloads and
stages the newest image and Flatpaks at 22:00; the PC reboots at 22:50 to apply them. The reboot skips a night
when uupd still runs, when the screen is unlocked (someone uses the PC), or when held:
`ssh jesse@kidpc-<name> 'sudo -n touch /run/hawkins-hold-reboot'` (gone at the next boot). A merge to `main`
reaches the PCs the same night; a bad image rolls back from the boot menu (previous deployment).
Why log: `ssh jesse@kidpc-<name> journalctl -u hawkins-maintenance-reboot --since yesterday`.

Git flow: issue, branch `<issue>-<slug>`, PR, wait for green build, `gh pr merge N --merge`.
Never push to `main`. Changes under `recipes/`, `files/` or `catalog/` rebuild the image.
Changes under `admin/`, `ansible/` and `docs/` do not.

## 6. Per-PC settings (Ansible, in `ansible/`)

Always `--check -l kidpc-leo` first. Second run = `changed=0`.

| Playbook | Does |
| --- | --- |
| `timekpr.yml` | Screen time limits, warnings, schedules |
| `firefox-policy.yml` | Firefox rules: DNS-over-HTTPS off, 1Password and uBlock Origin, YouTube Shorts blocked, no other extensions, no new-tab stories |
| `lockdown.yml` | Blocks user-installed Flatpaks |
| `menu-admin.yml` | Admin menu for jesse |
| `principia.yml` | Principia AppImage (pinned version) |
| `lmms.yml` | LMMS starter projects, soundfont, MIDI README |
| `display.yml` | Dummy display plugs: off while a real monitor is connected (layout written at boot, #175) |
| `build-sudo.yml` | Passwordless sudo for jesse. **Remove when the build ends** (`-e state=absent`, #30) |

## 7. Music (LMMS and the Akai MPK Mini)

- Starter projects and the controller guide are in each PC at `~/Documents/lmms/projects/`.
- Rebuild the projects: `python3 admin/make-lmms-projects.py`, then `ansible-playbook lmms.yml`.
- Live controller input is unproven (issue #73). The README there has the test steps.

## 8. Not in the repo (done by hand)

- AdGuard rules: edited on homelab through its API. Never put credentials in the repo.
  Exception: SECTION 4 (web games) is written by the `kidpc-webgames` timer. Do not edit it by hand.
- Minecraft: Prism Launcher has the family Microsoft account copied from Juno (Dec 5).
  A new PC needs the same copy.
- 1Password: installed by Firefox policy. Each kid signs in once.

## 9. Open items (Dec 6)

- Whitelist (deny by default) for the kid PCs (#33).
- Remove build sudo at the end of the build (#30). It breaks the daily timer and the web report's
  history source until a replacement is chosen.
- Live MPK input in LMMS (#73).
- Not built: Grafana report (#36). Focus time (awatcher) and daily usage history (#89) are built.
- Unexplained: Ruby's timer was stopped from 08:20 to 16:30 on Dec 5.
- Steam appears to run overnight on the PCs (steam servers contacted until 01:20).
