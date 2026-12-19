# Ansible (per-PC settings, run from homelab)

The image holds the OS and system packages. Ansible holds what differs per PC
or per kid. Never put secrets here: the repo is public.

Requires: `sudo dnf install ansible-core` on homelab (2.22.0 tested).
Run from this folder (it picks up `ansible.cfg`); it asks for jesse's sudo password once.

| Playbook | What it does |
| --- | --- |
| `timekpr.yml` | Timekpr-nExT global settings and each kid's hours, game time, lockout; kid desktop tidy-up and quiet settings (`tasks/`) |
| `credits.yml` | Fun credits: awatcher per kid session, aw-watcher-web forward, credit engine, My Screen Time |
| `guard.yml` | Root timer: restores the Firefox policy, alerts on VPN, Mozilla account, watcher down |
| `firefox-policy.yml` | Firefox enterprise policy: DoH off, forced extensions, VPN off |
| `display.yml` | Dummy display plug off while a real monitor is connected |
| `maintenance.yml` | Nightly window: updates at 22:00, reboot at 22:50 unless the PC is in use |
| `lockdown.yml` | Blocks user-scope Flatpak installs for kid and guest |
| `menu-admin.yml` | Full admin menu for `jesse` only |
| `principia.yml` | Principia AppImage, pinned by version and sha256 |
| `lmms.yml` | LMMS starter projects and SoundFont |
| `build-sudo.yml` | Temporary passwordless sudo for the build phase; remove with `-e state=absent` |

Tests: `bash tests/run.sh` (offline, no PC touched). It runs `timekpr.yml` against a Timekpr mock
(syntax, check mode sends nothing, apply, second run `changed=0`) and every `tests/test_*.py`.

```bash
cd ansible
ansible-playbook timekpr.yml --check -l kidpc-leo   # dry run: lists what would change
ansible-playbook timekpr.yml -l kidpc-leo           # apply to one PC
ansible-playbook timekpr.yml                        # apply to all
```

Edit limits in `group_vars/kidpcs.yml`. A second run with no edits reports `changed=0`.
