# Operator handover: hawkins-kids-bazzite

For a new Claude session (or person) that must run, watch and fix this system without the build history.
Read this file first. It is the summary; the other docs are the detail. Written Dec 18, 2026, the day the
system went live. Update it when something here changes.

## 1. What this is

Three kid desktops (Bazzite KDE, a custom image) with screen time, game time, web filtering, a
fun-credit economy and parent controls from the phone. Live in enforce mode for all three kids since
Dec 18, 2026, 07:41. Phase now: maintenance and polish.

The kids use these PCs every day. Treat every PC, the homelab timers and `main` as production.

## 2. How to read in (protect your context)

| Order | File | Why | Size |
| --- | --- | --- | --- |
| 1 | `docs/handover.md` (this) | What runs, how to check it, the rules | short |
| 2 | `CLAUDE.md` | Autonomy, hard limits, git flow, testing | 113 lines |
| 3 | `docs/tooling-guide.md` | Which command for which job | 230 lines |
| 4 | `docs/plan.md` | Decisions and lessons, by date. **Do not read it whole.** `grep -n '#<issue>'` or a keyword, then read that section | 530 lines |
| as needed | `docs/credits-design.md` | The credit engine rules (FUN, PC TIME, bank, sales) | 140 lines |
| as needed | `docs/parent-cheat-sheet.md` | What the parents can do from the phone | 76 lines |
| as needed | `docs/wall-display.md` | Kindle wall display | 105 lines |

Open work: `gh issue list` (milestones M2 to M9; `parking-lot` = ideas, not scheduled).
`python3 admin/kidpc-state.py` shows the 3 PCs side by side; it is the fastest way to see "now".

## 3. Inventory

| Thing | Where | Notes |
| --- | --- | --- |
| kidpc-juno, kidpc-leo, kidpc-ruby | LAN .20, .21, .22 | Same hardware: 512 GB NVMe (`/var/home`), 1 TB HDD (`sda`). Bazzite F45, Plasma 6 Wayland. Autologin to the kid |
| Accounts on each PC | `jesse` (uid 1001, wheel), the kid (uid 1000), `guest` | Root login off. SSH key only: `ssh jesse@kidpc-<name>` |
| homelab (Fedora 45) | runs the repo clone, the user timers, Ansible | **Never reboot, suspend or power off homelab** |
| Repo | github.com/JesseHawkins/hawkins-kids-bazzite | **PUBLIC.** `main` is protected and is production |
| Image | built by GitHub Actions (BlueBuild) on every merge that touches `recipes/`, `files/`, `catalog/` | PCs pull it in the nightly window |
| AdGuard Home | origin .250, replica .251 | Kid DNS filter. Credentials: `/srv/homelab/config/secrets/adguard.env` (never print) |
| ntfy | `https://ntfy.thehawkins.us` (on the NAS) | Topics `kidpcs` (alerts, replies), `kidpcs-ctl` (parent commands) |
| TidyQuest | `tidyquest.thehawkins.us` via caddy-nas | Chores. Kid IPs skip Authentik (front Caddy `@kids` rule); TidyQuest login still applies |
| UniFi (USG-Pro-4) | gateway | Key: `/srv/homelab/config/secrets/unifi.env`. Traffic rules do not work on this gateway (plan.md, Dec 14) |
| NAS | holds ntfy, AdGuard replica logs, `automation-support` share | **Never delete or change NAS data** |

## 4. What runs, where, when

### On each PC

| Unit | When | Does |
| --- | --- | --- |
| `hawkins-credits.timer` (root) | every 30 s | Credit engine `/usr/local/libexec/hawkins-credits`: FUN and PC TIME meters, sets Timekpr, sends warnings. Config `/etc/hawkins/credits.json`; data `/var/lib/hawkins-credits/` (log 14 days, days 60 days) |
| Timekpr-nExT | always | Enforces PC hours and PlayTime (kills games). Log `/var/log/timekpr.log` |
| `hawkins-screentime` timer | every minute | Game windows to the minute (off in enforce mode; the engine does it) |
| `hawkins-guard.timer` (root) | every minute | Restores the Firefox policy if changed; alerts on Firefox VPN, Mozilla account, watcher down |
| `hawkins-awatcher.service` (user, kid and guest) | in each graphical session | awatcher 0.4.0 (built from source, pinned sha256): focused window, idle. Port 20000+uid |
| `hawkins-aw-web.socket` (user, kid only) | always in the kid's session | Forwards 127.0.0.1:5600 (aw-watcher-web in Firefox) to the kid's awatcher |
| uupd | 22:00 daily | Downloads and stages the new image and Flatpaks |
| `hawkins-maintenance-reboot` | 22:50 daily | Reboots to apply. Skips when uupd still runs, the screen is unlocked, or `/run/hawkins-hold-reboot` exists |

Kid hours (`timekpr_schedule_sets` in `ansible/group_vars/kidpcs.yml`): school days PC 07:30-20:00,
games 16:15-19:30 (Wed 14:15). Out of school and weekends PC 08:30-20:00, games 09:30-19:30.
School breaks come from `local/calendars/` (gitignored). Winter break: Dec 19, 2026 to Jan 3, 2027.

### On homelab (user units of `jesse`, files in `admin/systemd/`)

| Timer | When | Does |
| --- | --- | --- |
| `kidpc-webgames` | every minute | Writes the managed web-games section of the AdGuard rules for the kid IPs |
| `kidpc-infractions` | every 2 min | Blocked-site alerts to ntfy |
| `kidpc-credits` | every 5 min | Pushes parent inputs (awards, days, sales) to the PCs |
| `kidpc-wall` | every 5 min | Kindle wall display image |
| `kidpc-schedule` | 00:10 | Applies the day's Timekpr schedule from the school calendar |
| `kidpc-usage-snapshot` | 20:10, 23:50 | Day files of DNS, Firefox, Steam, apps per kid in `local/usage/` |
| `kidpc-weekly` | 23:55 daily, Sun 18:00 | Collects day files and website minutes; sends the weekly report on Sunday |
| `kidpc-ctl.service` | always | Listens on `kidpcs-ctl` for parent commands |
| `kidpc-tidyquest.service` | always (polls 20 s) | Chore ticks to ntfy approvals to FUN awards |

The main clone (`/home/jesse/ai-root/claude/hawkins-kids-bazzite/hawkins-kids-bazzite`) runs these
timers. `git pull` in it deploys `admin/` changes. Work in worktrees, not in the main clone.

## 5. Data

| Data | Where | Sensitivity | Backup |
| --- | --- | --- | --- |
| Secrets (ntfy tokens, kid passwords, TidyQuest, calendar URL) | `local/secrets/` (0600, gitignored) | High | **Unknown: check that homelab's backup covers the repo clone's `local/`** |
| Parent ledger, awards, proposals | `local/credits/` | Kid data | same |
| Usage history (DNS, web, games per day) | `local/usage/` | Kid data | same |
| School calendars | `local/calendars/` | Says which school the kids attend: keep out of git | same |
| Engine state, logs, day files | each PC, `/var/lib/hawkins-credits/` | Kid data | **None.** Weekly collect copies day files to homelab |
| Kid home folders (art, music, saves) | each PC, `/var/home/<kid>` | Kid data | **None.** Restic is planned, not built (#27, #35) |
| ActivityWatch data | each PC, kid's `~/.local/share/activitywatch` | Kid data | None |

## 6. Health checks (run these; compare with the expected result)

| Check | Command | Healthy |
| --- | --- | --- |
| PCs match each other | `python3 admin/kidpc-state.py` | `0 row(s) differ` (a `!` row is drift) |
| Meters and watchers | `python3 admin/kidpc-credits.py status` | every kid has a mode `enfor`, no `(watcher not running)` |
| Engine errors today | `ssh jesse@kidpc-<pc> "sudo -n grep -c -e tk_err -e aw_err -e notify_err /var/lib/hawkins-credits/log/$(date +%F).jsonl"` | 0 |
| Last night's update and reboot | `ssh jesse@kidpc-<pc> 'journalctl -b -1 -u hawkins-maintenance-reboot -o cat; rpm-ostree status --booted'` | Rebooted at 22:50 or a logged reason to skip; booted image = newest build |
| Image build | `gh run list --limit 5` | Last merge build green |
| Guard | `ssh jesse@kidpc-<pc> 'sudo -n journalctl -u hawkins-guard --since today -o cat'` | No restores, no alerts you cannot explain |
| Web-games DNS section | `python3 admin/kidpc-webgames-dns.py --status` | Both AdGuard servers in step; verdicts as listed |
| Homelab timers | `systemctl --user list-timers 'kidpc-*'; systemctl --user --failed` | All scheduled; no failed units |
| Chores bridge | `python3 admin/kidpc-tidyquest.py status` | Runs without an error; `pending` lists ticks waiting for a parent |
| Ansible drift | `cd ansible && ansible-playbook <playbook>.yml --check` | `changed=0` |
| Offline tests | `bash ansible/tests/run.sh` | `PASS` |
| PC disk | `ssh jesse@kidpc-<pc> df -h /var/home` | Under 80 %. **`/` shows 100 %: normal** (read-only composefs image) |

## 7. Alerts that already exist (consume them; do not duplicate)

All go to ntfy `kidpcs`: blocked-site lookups (homelab, 2 min), Firefox VPN or Mozilla account or
policy change (PC guard, 1 min), awatcher down 3 min in an active session (guard restarts it),
games closed by Timekpr, TidyQuest down 15 min, TidyQuest strict mode off, chore approvals.
Parents read `kidpcs` on their phones. Do not flood it: an IT alert channel should be a separate topic.

## 8. Rules of engagement for an automated operator

- Inherit the hard limits in `CLAUDE.md`: no secrets in the repo, no NAS data changes, homelab never
  reboots, no force pushes, no rewriting `main`. PCs may reboot, but see the next rule.
- **Kid time is off limits for changes.** Kids use the PCs from 07:30 (08:30 off school) to 20:00.
  Make changes that a kid could notice (reboots, Firefox restarts, Plasma restarts, Timekpr runs) in
  the 22:00 to 23:00 window, or when Jesse says a PC is free. Reading state is fine at any time.
- `timekpr.yml` resets the allowed hours: it ends any extension or gift a parent gave today. Do not
  run it in kid hours without a reason.
- Steam: normal launches only. No client automation, nothing that risks a ban or lock of the kids'
  accounts.
- Kid passwords (`local/secrets/kid-passwords.env`) are for real-screen tests only. Never on a command
  line, never in output. `admin/kidpc-input.py` handles them.
- **GitHub issues in this repo are public.** Security findings (exposed ports, weak config, intrusion
  signs) and anything with names of family accounts go to a private tracker, not here.
- Kid data (usage, ledgers, calendars, screenshots) stays in `local/` or on the PCs. Never in git, never
  in an outside service.
- Other Claude sessions may work on this repo at the same time (Dec 18: a TidyQuest session). Pull
  first; one branch per issue; resolve conflicts by keeping both sides' notes in plan.md.
- Ansible: `--check -l kidpc-leo`, apply to leo, second run `changed=0`, then ruby and juno.
- Prove on the PC, not only in CI. Say what is proven and what is not.

## 9. Known risks and debt (security first)

| Risk | Issue | Note |
| --- | --- | --- |
| Passwordless sudo for `jesse` on the PCs (build mode) | #30 area, `build-sudo.yml` | Must go when the build ends. The usage snapshot and daily timer depend on it: choose a replacement first (narrow sudoers rules) |
| Secrets in plain env files on homelab | #30 | Ansible Vault or similar planned |
| No backups of PCs or kid files | #27, #35 | Restic to NAS and local HDD planned, not built |
| `local/` on homelab backup unverified | none | Holds secrets and all kid history |
| Secure Boot: firmware lacks the 2023 Microsoft UEFI CA | #133 | bootloader-update fails |
| TidyQuest trusts kid IPs (no Authentik) | plan.md Dec 18 #167 | Registration is off; a new LAN device on a kid IP would skip Authentik |
| Firefox extensions install as "latest" from addons.mozilla.org | firefox-policy.yml | Not pinned; Firefox updates them |
| aw-watcher-web sends to a fixed port 5600 | #94 | Guest browsing during a kid session can land in the kid's data until upstream PR ActivityWatch/aw-watcher-web#277 ships |
| Engine logs warnings for users without a session | #171 | Log noise; a late guest login misses the 15-minute warning |
| No monitoring agent on the PCs | #28 | Health is read over SSH today |
| Remote desktop needs manual steps | #29 | |
| Steam seemed to run overnight (Dec 6) | tooling-guide §9 | Unexplained |

## 10. Gotchas that cost hours

- rpm-ostree: `/usr` is read-only. Files under `/var` and `%post` groups in the image do not reach
  installed PCs: use `/usr/share/factory` + `tmpfiles.d` and `sysusers.d`. `/etc` changed on a PC is
  not replaced by image updates.
- Timekpr: trust `/var/lib/timekpr/config/timekpr.<user>.conf` over `timekpra --getuserinfo` for
  PlayTime booleans (#2). `--settimeleft X` gives min(X, allowed hours left).
- Ansible: `usetty = False` in `ansible.cfg` (systemd 258 writes a marker to the sudo pty, #13). An
  apostrophe in a shell comment inside a task breaks argument parsing.
- KDE app cache (sycoca) sees changes by folder time only: touch the folder after rewriting a file in
  it. `kbuildsycoca6` through runuser exits 255 silently.
- `ydotool type` drops Shift on these PCs. Use `admin/kidpc-input.py` (sends explicit Shift).
- A shell heredoc ends an `&&` chain: commands after it run even if an earlier step failed.
- Never start a text console (`systemd-run TTYPath=`) on a PC: kmscon kept DRM master and Juno's screen
  showed text until a reboot (Dec 16).
- Firefox reads its policy only at start. A Firefox left open for days runs the old policy.
- DPMS blanks idle screens: wake (move the mouse) before a visual check.
- `qdbus6` is not installed on the PCs: use `gdbus` or `busctl`.
- A git tag runs the workflows of the tagged commit. Tag only commits whose `build.yml` limits push
  builds to `main` (6c955a5 and later); a build from an old commit could publish an old image (Dec 19).
- KDE re-registers app shortcuts at every login from the system desktop files: remove a shortcut in the
  image, not per user (#155). Test shortcuts with a real key press after a reboot.
- CI runs the tests in Fedora 45 as uid 1001 and on UTC runners: no test may assume uid 1000 or a time zone
  (`tests/run.sh` sets house time).

## 11. Starter prompt for the IT-team project

Paste this into the new session. Adjust paths if the new project lives elsewhere.

```text
You are the IT department for the Hawkins home: the homelab server, the NAS, the network, the services on
them (Immich, Authentik, Jellyfin, AdGuard, ntfy, Caddy, TidyQuest and the rest) and the three kid PCs of
the hawkins-kids-bazzite project. Jesse is the owner. Your job: keep everything secure, current, backed up,
working and used, with as little of Jesse's time as possible, and leave a written record of everything.

Start by reading, in this order and nothing more until you need it:
1. /home/jesse/ai-root/claude/hawkins-kids-bazzite/hawkins-kids-bazzite/docs/handover.md (the kid PC
   system: what runs, health checks, rules, known risks). Its rules of engagement (section 8) bind you.
2. The homelab's own docs and configs (find them; do not guess). Inventory before you change anything.

What Jesse wants (his words, Dec 18): look at the whole infrastructure top to bottom on a regular
interval; make sure it is tight, secure, updated, backed up and working; no intrusions; people actually
use the services; no stale accounts; no disks filling up; every endpoint's OS updated. Do the work, and
note what you found: a knowledge base of "this broke because of this, here is what was done, here is how
the patch went in, here is how it was tested". Some checks nightly, some near real time.

Your first deliverable is a design for Jesse to approve, not changes. It must cover:
- Inventory: every host, service, account store, disk, backup job and update path, from the systems.
- Check tiers: near real time (service down, intrusion signs, disk full), nightly (updates, backups
  restorable, certificates, drift, accounts), weekly (usage, stale accounts, restore test, trends).
- Where each check runs (systemd timers, scheduled Claude Code runs, existing tools such as Uptime Kuma
  or Prometheus if present). Prefer off-the-shelf tools; pin versions.
- Tickets and knowledge base: where they live. This repo's issues are public, so security findings need a
  private tracker. Each fix gets a record: symptom, cause, change, test, rollback.
- An autonomy policy by risk: what you fix alone (with a record), what you fix in a maintenance window,
  what needs Jesse's yes. Default to report-only until Jesse approves a tier.
- Alerts: a separate ntfy topic for IT; the kid-PC topic `kidpcs` belongs to the parents.
- Your own safety: least privilege, no secrets in output or git, how a runaway job is stopped.

Hard limits until Jesse says otherwise: never reboot, suspend or power off homelab; never delete or change
data on the NAS; never print secrets; no force pushes; ask before anything that could lock out an
account, break the network, or interrupt the kids' PCs during kid hours (07:30 to 20:00).
```
