# CLAUDE.md: hawkins-kids-bazzite

Custom Bazzite KDE image and per-PC automation for three kids' desktops. Read
`docs/plan.md` first: it is the source of truth for design, decisions and lessons. Open work is
in GitHub issues, grouped by milestone (M2 to M7); parked ideas carry the `parking-lot` label.

## Where you run

- Claude Code runs on **homelab** (Fedora 45), in this repo clone, as `jesse`.
- PCs: `kidpc-leo` (kid `leo`), `kidpc-ruby` (`ruby`), `kidpc-juno` (`juno`). Same hardware,
  same image. Accounts on each: `jesse` (admin, wheel), the kid, `guest`.
- SSH: `ssh jesse@kidpc-<name>`, key only. Root login is off.
- **sudo on the PCs is passwordless for `jesse` during the build** (`ansible/build-sudo.yml`, #11).
  Run sudo commands yourself over `ssh jesse@kidpc-<name> 'sudo -n ...'`. Remove it at the end of
  the build: `ansible-playbook build-sudo.yml -e state=absent`. Passwordless sudo does not lift the
  rules below: leo first, nothing disruptive while kids may be on.
- **kidpc-leo is the test PC.** Do not change kidpc-ruby or kidpc-juno until the change has
  passed on leo and Jesse says go.
- Kids may be using the PCs. Never reboot, run `admin/kidpc-sync.sh`, log anyone out, or apply
  Timekpr limits without Jesse's OK in this session.

## How Jesse works

- Terse, procedure-style replies. One step at a time. Numbered steps, one action each,
  imperative verb first. Exact commands in one code block.
- Don't guess. Read state from the system (command output), not from labels, memory or
  assumptions. Trust that Jesse ran what you asked; ask for output.
- Say when you don't know or are estimating. Don't call something a bug until you've shown it
  is one; say what is proven and what isn't.
- Test scripts before handing them over (see Testing).
- Prefer open-source, off-the-shelf tools. Pin versions.
- Never use em dashes in anything you write.

## Repo layout

| Path | What | Triggers image build |
| --- | --- | --- |
| `recipes/recipe.yml` | BlueBuild recipe | yes |
| `files/system/` | Copied into the image at `/` | yes |
| `files/scripts/` | Build-time scripts (`type: script` module) | yes |
| `catalog/` | Kid software list and menu generator. Edit `software.yml`, run `python3 catalog/gen_menu.py`, commit the generated `files/system/` output | yes (writes `files/system/`) |
| `admin/` | Shell scripts run from homelab (`kidpc-sync.sh`, `kidpc-rebase.sh`, `kidpc-wake.sh`); `admin/drafts/` parked work | no |
| `ansible/` | Per-PC config. Run from `ansible/` (uses `ansible.cfg`, prompts for sudo password) | no |
| `docs/` | Plan and notes | no |

Every merge to `main` that touches the image paths builds a new image, and the PCs install it
on their next daily update even without `kidpc-sync.sh`. Treat `main` as production.

## Git workflow

1. One branch per issue: `<issue>-<short-slug>` (for example `2-getuserinfo-mismatch`).
2. Small commits; message says what and why. Reference the issue (`Refs #2`).
3. Push and open a PR with `Closes #N`. For image changes, the PR build must be green.
4. **Merge rule (Dec 3, Jesse's OK):** `main` is protected (PR plus green build; admins can bypass).
   Claude may merge a PR with `gh pr merge N --merge` only when ALL hold: the build check is green,
   the PR touches only `docs/`, `ansible/`, `catalog/`, `admin/` or `CLAUDE.md`, and it is not a
   rule change that widens Claude's own permissions (Jesse merges those). Anything under
   `recipes/` or `files/`: Jesse merges. Never push to `main` directly.
5. After merge: image changes go to kidpc-leo first (`bash admin/kidpc-sync.sh kidpc-leo`, with Jesse's OK).
6. Update `docs/plan.md` (Status, Decisions, Lessons) in the same PR when behavior or a decision changes.

Issues: new work gets an issue with a "Done when" checklist, a milestone, and labels
(`area:*`, `type:*`, `needs-jesse`, `blocked`, `in-progress`). Ideas that are not scheduled get
`parking-lot` and no milestone. Close issues through PRs or with a comment saying how it was verified.

## Testing

- Ansible: `bash ansible/tests/run.sh` runs `timekpr.yml` against `tests/timekpra-mock` (no PCs
  touched): syntax, check mode sends nothing, apply, second run `changed=0`. Run it after any
  change under `ansible/`. Also `ansible-lint --offline` if installed.
- Against a PC: always `--check -l kidpc-leo` first, then apply to leo, then a second run must be `changed=0`.
- Image: shell scripts `bash -n`; YAML parses; for `tmpfiles.d`/`sysusers.d`, test with
  `systemd-tmpfiles --root=<tmp>` / `systemd-sysusers --root=<tmp>`.
- Never assume a build or deploy worked: check the Actions run, then check the PC.

## Known platform facts (see docs/plan.md for detail)

- Fedora 45, Python 3.15, Plasma Wayland. `rpm-ostree` image-based: `/usr` read-only.
- Package files under `/var` and `%post` groups do not reach installed PCs: use
  `/usr/share/factory` + `tmpfiles.d` (`C`) and `sysusers.d`.
- `/etc` files changed locally are not replaced by image updates; manage daemon-rewritten config with Ansible.
- Timekpr: trust `/var/lib/timekpr/config/timekpr.<user>.conf` over `timekpra --getuserinfo` for PLAYTIME booleans. Cause: client prints `str(dbus.Boolean)`, which is `"1"` (#2).
- Ansible prints `Module invocation had junk after the JSON data` on every task; results are correct (#13).

## Never

- Secrets in the repo (it is public): passwords, keys, tokens, Wi-Fi keys. Use prompts or Ansible Vault.
- `provision-kidpcs.sh` in the repo (it holds passwords).
- Changes to ruby or juno before leo passes.
- Force pushes, rewriting `main`, or deleting branches you didn't create.

## Current focus (Dec 2, 2026)

Milestone **M2 Screen time**. Next actions, in order:

1. #2: read how `timekpra` prints the PLAYTIME keys (command in the issue; no sudo needed).
2. #3: Jesse re-runs `timekpr.yml` on leo (needs sudo password).
3. #4, #5, #6: tests on leo with a kid session (needs Jesse and Leo).
4. #8 limits, #7 guest decision, then #9 rollout.

Workflow setup in M3: #10 Claude Code setup, #11 sudo decision, #12 protect `main`.
