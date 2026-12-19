# hawkins-kids-bazzite

[![checks](https://github.com/JesseHawkins/hawkins-kids-bazzite/actions/workflows/checks.yml/badge.svg)](https://github.com/JesseHawkins/hawkins-kids-bazzite/actions/workflows/checks.yml)
[![image build](https://github.com/JesseHawkins/hawkins-kids-bazzite/actions/workflows/build.yml/badge.svg)](https://github.com/JesseHawkins/hawkins-kids-bazzite/actions/workflows/build.yml)
[![release](https://img.shields.io/github/v/release/JesseHawkins/hawkins-kids-bazzite)](CHANGELOG.md)
[![license](https://img.shields.io/github/license/JesseHawkins/hawkins-kids-bazzite)](LICENSE)

**Three kids' Linux desktops, run like production infrastructure.** A custom immutable OS image,
per-PC configuration as code, and a home-grown screen-time economy that the kids can see and earn
from. Built in 18 days by one person working with [Claude Code](https://claude.com/claude-code) as
the engineer, and in daily use by three kids since December 18, 2026.

<p align="center"><img src="docs/images/kid-desktop.jpg" width="720" alt="A kid's desktop: KDE Plasma with a short taskbar of approved apps"></p>

## What it does

| For the kids | For the parents | For the admin |
| --- | --- | --- |
| 48 creative and learning apps in a menu named for what each app does ("Make Music", "Fly Through Space") | Alerts on the phone: games closed, blocked sites, bypass tries | One signed OS image for all PCs, updated nightly, rollback in one command |
| Two visible meters: **FUN** (games, YouTube) and **PC TIME** (everything) | Award FUN, approve asks, declare sick days and free days from the phone | Per-PC settings in Ansible, idempotent, tested against a mock |
| Warnings at 15, 5 and 1 minute, then "save now"; the last ones centered over full-screen games | Chores in TidyQuest earn FUN after a parent taps Approve | Health checks, a handover doc, a decision log with lessons |
| A "My Screen Time" page, and a way to ask for more | Weekly report with website minutes and suggested "sales" | CI: tests, lint, secret scan on every PR |

The rules come from a week of measured usage and the research literature (AAP, ABCD study); the
family set the numbers. See [`docs/credits-design.md`](docs/credits-design.md).

## How it works

```mermaid
flowchart LR
  GH[GitHub: PR, CI,<br/>BlueBuild image] -->|signed image, nightly| PC
  subgraph PC[Each kid PC: Bazzite KDE]
    AW[ActivityWatch] --> ENG[Credit engine] --> TK[Timekpr-nExT]
  end
  HL[Homelab: Ansible,<br/>AdGuard rules, reports] -->|SSH, DNS| PC
  PC -->|alerts| NTFY[ntfy]
  NTFY -->|push| P((Parents))
  P -->|commands| NTFY
```

- **Image layer** ([`recipes/`](recipes), [`files/`](files), [`catalog/`](catalog)): Bazzite KDE
  (Fedora Atomic) plus Timekpr-nExT, the app catalog and lock-downs. Built by BlueBuild in GitHub
  Actions, signed with cosign, pulled by the PCs at 22:00 and booted at 22:50.
- **Ansible layer** ([`ansible/`](ansible)): Timekpr limits, the credit engine, Firefox policy,
  the guard, the kid desktop. Every playbook is idempotent: a second run reports `changed=0`.
- **Homelab layer** ([`admin/`](admin)): DNS rules per kid in AdGuard Home, parent commands over
  ntfy, usage history, the weekly report, a Kindle wall display.

Details and diagrams: [`docs/architecture.md`](docs/architecture.md).

## Built with AI, engineered like production

This project is a working example of AI-assisted engineering with a human in charge.
[`docs/ai-workflow.md`](docs/ai-workflow.md) shows the full model. In short:

- **A written contract.** [`CLAUDE.md`](CLAUDE.md) gives the AI autonomy where mistakes are cheap
  (kid PCs, merges after green CI) and hard limits where they are not (secrets, the NAS, the
  homelab server, `main`'s history). Policy about the kids is always the parent's call.
- **Issue, branch, PR, CI, deploy to one PC, verify on the real screen, roll out.** 90+ merged PRs,
  most tied to an issue with a "Done when" list.
- **Evidence, not assertions.** Fixes are proven on the hardware: real key presses, screenshots,
  journal lines. When a fix passed every check but failed a real key press, the root cause was
  traced into KDE's source and fixed in the image ([#155](https://github.com/JesseHawkins/hawkins-kids-bazzite/issues/155)).
- **A decision log.** [`docs/plan.md`](docs/plan.md) records each decision, its reason and the
  lesson, by date.
- **Off-the-shelf first.** Timekpr-nExT enforces, ActivityWatch measures, AdGuard filters, ntfy
  notifies. The custom code is the glue and the rules.

## Quality gates

| Gate | What | Where |
| --- | --- | --- |
| Offline tests | Ansible idempotence on a Timekpr mock; credit engine scenarios; reports; guard; desktop tasks | [`ansible/tests/`](ansible/tests) |
| Lint | shellcheck, yamllint (strict), Ansible syntax for every playbook | [`checks.yml`](.github/workflows/checks.yml) |
| Generated files | Kid menu matches the catalog | `python3 catalog/gen_menu.py --check` |
| Secrets | gitleaks over the full git history | [`checks.yml`](.github/workflows/checks.yml) |
| Supply chain | Actions pinned by commit SHA; downloads pinned by sha256; awatcher built from source at a pinned commit; signed images | [`docs/dependencies.md`](docs/dependencies.md) |
| Branch protection | PR plus green image build to merge to `main` | GitHub settings |
| On the hardware | Leo's PC first, then the others; second Ansible run `changed=0` | [`CLAUDE.md`](CLAUDE.md) |

Run the tests locally:

```bash
bash ansible/tests/run.sh            # needs ansible-core 2.22 and PyYAML
python3 catalog/gen_menu.py --check
```

## Repository layout

| Path | What | Ships via |
| --- | --- | --- |
| [`recipes/recipe.yml`](recipes/recipe.yml) | BlueBuild recipe: base image, packages, Flatpaks | Image build |
| [`files/system/`](files/system) | Files copied into the image at `/` | Image build |
| [`files/scripts/`](files/scripts) | Build-time scripts | Image build |
| [`catalog/`](catalog) | Kid software list and the menu generator | Image build (generated files) |
| [`ansible/`](ansible) | Playbooks, engine and guard sources, tests | `ansible-playbook` from homelab |
| [`admin/`](admin) | Homelab tools and user timers | `git pull` on homelab |
| [`docs/`](docs) | Design, decisions, guides | Read |

## Documentation

| Doc | For |
| --- | --- |
| [`docs/architecture.md`](docs/architecture.md) | How the parts fit, with diagrams |
| [`docs/ai-workflow.md`](docs/ai-workflow.md) | How this was built with Claude Code |
| [`docs/handover.md`](docs/handover.md) | Operators: what runs, health checks, risks |
| [`docs/tooling-guide.md`](docs/tooling-guide.md) | Which command for which job |
| [`docs/plan.md`](docs/plan.md) | Decisions and lessons, by date |
| [`docs/credits-design.md`](docs/credits-design.md) | The FUN and PC TIME rules and why |
| [`docs/dependencies.md`](docs/dependencies.md) | Every dependency, its version, and the review calendar |
| [`docs/parent-cheat-sheet.md`](docs/parent-cheat-sheet.md) | Phone commands for the parents |
| [`SECURITY.md`](SECURITY.md) | Threat model (the kids are the adversary) |
| [`CHANGELOG.md`](CHANGELOG.md) | Every release |

## Status and roadmap

Live since December 18, 2026. Open work is in
[issues, grouped by milestone](https://github.com/JesseHawkins/hawkins-kids-bazzite/milestones):
M5 accounts and Steam, M6 reliability (backups, monitoring), M7 homelab side (Grafana, LanCache,
Minecraft server). Ideas without a date carry the `parking-lot` label.

Known limitation: the HP firmware lacks the Microsoft UEFI CA 2023 certificate, so the PCs cannot
take a future shim signed only with it ([#133](https://github.com/JesseHawkins/hawkins-kids-bazzite/issues/133)).

## Using the image

The image is public, but it is built for these three PCs: it expects the accounts, the homelab and
the Ansible state described above. To rebase a Fedora Atomic PC onto it anyway:

```bash
bootc switch ghcr.io/jessehawkins/hawkins-kids-bazzite:latest      # first, unsigned, to get the keys
systemctl reboot
bootc switch --enforce-container-sigpolicy ghcr.io/jessehawkins/hawkins-kids-bazzite:latest
systemctl reboot
cosign verify --key cosign.pub ghcr.io/jessehawkins/hawkins-kids-bazzite   # check the signature
```

`admin/kidpc-rebase.sh` does the same for the family PCs. Built on the
[BlueBuild](https://blue-build.org/) template and [Bazzite](https://bazzite.gg/) by Universal Blue.

## License

[Apache License 2.0](LICENSE).
