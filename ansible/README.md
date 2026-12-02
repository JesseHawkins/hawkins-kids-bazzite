# Ansible (per-PC settings, run from homelab)

The image holds the OS and system packages. Ansible holds what differs per PC
or per kid. Never put secrets here: the repo is public.

Requires: `sudo dnf install ansible-core` on homelab (2.22.0 tested).
Run from this folder (it picks up `ansible.cfg`); it asks for jesse's sudo password once.

| Playbook | What it does |
| --- | --- |
| `timekpr.yml` | Timekpr-nExT global settings and each kid's hours, game time, lockout |

```bash
cd ansible
ansible-playbook timekpr.yml --check -l kidpc-leo   # dry run: lists what would change
ansible-playbook timekpr.yml -l kidpc-leo           # apply to one PC
ansible-playbook timekpr.yml                        # apply to all
```

Edit limits in `group_vars/kidpcs.yml`. A second run with no edits reports `changed=0`.
