# How this project was built with AI

This system was built by one person, Jesse Hawkins, working with
[Claude Code](https://claude.com/claude-code) as the engineer. It runs on three real PCs that three
real kids use every day. It is not a demo. That fact shaped the whole process: every change had to
be safe, verifiable and reversible.

This page explains the working model: who decides what, how work flows, what the guardrails are,
and how claims get proven. The short version: **the AI writes and runs the code; the human sets
policy, owns the hardware and accounts, and the process makes every claim checkable.**

## 1. Roles

| Jesse (owner) | Claude Code (engineer) |
| --- | --- |
| Goals and policy: screen-time numbers, what content is allowed, guest rules | Design proposals, research, implementation, tests |
| Physical work: BIOS, cables, dummy display plugs | Deploys: image builds, Ansible runs, reboots of the kid PCs |
| Accounts and purchases: Steam, Google, Microsoft, DNS filter login | Verification on the real PCs, with evidence |
| Final say; can stop anything | Docs, decision log, issue tracking |

The contract is written down in [`CLAUDE.md`](../CLAUDE.md), which Claude Code reads at the start of
every session. It grants autonomy where mistakes are cheap and reversible (kid PCs, merges after a
green build) and draws hard lines where they are not.

## 2. Guardrails (from `CLAUDE.md`)

- **Hard limits:** no secrets in the repo (it is public); never change data on the NAS; never
  reboot the homelab server; no force pushes, no rewriting `main`.
- **`main` is production.** Branch protection: every change goes through a pull request with a
  green build. A merge that touches the image ships to the PCs on their next nightly update.
- **Escalate, don't decide:** purchases, accounts, credentials, physical work and any policy about
  the kids go to Jesse as questions.
- **Leo's PC first.** Test on one PC, then roll out to the other two.
- **When something looks odd: stop, research, pick the boring fix.** Read upstream docs and issues,
  prefer distro defaults and off-the-shelf tools over clever code someone must maintain forever.
- **Say what is proven and what is not.** "It should work" is not a status.

## 3. The loop

```mermaid
flowchart LR
  I[Issue with a<br/>Done-when checklist] --> B[Branch per issue]
  B --> T[Offline tests<br/>ansible/tests/run.sh]
  T --> PR[Pull request<br/>CI: checks + image build]
  PR --> M[Merge]
  M --> L[Deploy to Leo's PC]
  L --> V[Verify on the real screen<br/>screenshots, logs, key presses]
  V -->|pass| R[Roll out to Ruby and Juno<br/>second Ansible run: changed=0]
  V -->|fail| RC[Root cause, research,<br/>new fix]
  RC --> B
  R --> D[Decision and lesson<br/>in docs/plan.md]
  D --> C[Close the issue<br/>with the evidence]
```

Issues state when they are done (for example "Done when: second run `changed=0`, seen on screen").
An issue closes through the pull request that fixes it, or with a comment that says how it was verified.

## 4. Evidence over assertions: examples from the log

These come from [`plan.md`](plan.md) and the issue history. Each one is a place where the easy
answer was wrong and the process caught it.

**A fix that passed every check but failed a real key press (#155, #177).** Konsole had to be
unreachable for the kids. The first fix unregistered the Ctrl+Alt+T shortcut, and KDE's shortcut
registry confirmed it. After a reboot, a real key press injected into the kid's unlocked session
opened Konsole anyway. Reading the kglobalacceld source showed why: KDE re-registers app shortcuts
at every login from the system desktop files. The fix moved into the image (strip the shortcut
from the system files), and the proof became "reboot, press the keys, count Konsole processes: 0"
on all three PCs.

**A safety check, kept instead of silenced (#133).** The bootloader updater failed at every boot.
The upstream advice was to mask the service. The research found the cause: the HP firmware lacks
the Microsoft UEFI CA 2023 certificate, the newest HP BIOS for the model does not mention it, and fwupd's db updates are
paused on HP after test units bricked. The fix skips the service only while there is nothing to
update. When Fedora ships a new bootloader, the alarm comes back on its own. A mutation test
proved that the unit test catches a weaker condition.

**Tests that test the tests.** After a shell comment containing an apostrophe broke an Ansible
task twice in one day, a new test (`test_task_args.py`) runs every shell task through Ansible's
own argument splitter. It caught the same mistake again within the hour, before it reached a PC.

**A clean machine finds what home hides.** The first CI runs found two tests that passed only on
homelab: one read times as house-local (the runner is on UTC), one assumed the user is uid 1000.
Both were reproduced locally (`TZ=UTC`, a uid-1001 container) before the fix, and CI now runs the
tests in Fedora 45 as uid 1001 on purpose.

**The tool that lies (#2).** `timekpra --userinfo` printed PLAYTIME settings as off while they
were on. Instead of trusting the output, the investigation traced it to the client printing
`str(dbus.Boolean)`. The playbooks now read Timekpr's saved file.

**Real-screen tests.** `admin/kidpc-input.py` drives the kid's real session (keyboard, mouse,
screenshots) for tests. Nightly reboot checks look at the actual screen for pop-ups. That is how
a KDE donation pop-up was found: the setting lived in `kded5rc`, not `kded6rc` as the name suggests.

**Data before policy (#89).** Before any rule changed access, a week of usage history was
collected. The fun-credit design ([`credits-design.md`](credits-design.md)) cites that data and the
research literature (AAP, ABCD study) for each rule, and the family set the numbers.

## 5. By the numbers (Nov 30 to Dec 19, 2026)

| | |
| --- | --- |
| Merged pull requests | 91 |
| Issues filed / closed | 86 / 50 |
| Image builds (CI runs) | 180+ green |
| Offline test files | 18 Python test files plus an Ansible idempotence run on a mock, in [`ansible/tests/`](../ansible/tests) |
| Code | about 8,500 lines of Python, 2,700 of YAML, 600 of shell |
| Decision log | [`plan.md`](plan.md), about 600 lines, dated sections with lessons |
| Days from template to go-live | 18 (Nov 30 to Dec 18) |

## 6. What the human still did

- Defined the goals and every policy number, after reading the research summary.
- Bought and installed the hardware, set the BIOS, seated the dummy plugs.
- Created and owns all accounts and credentials; secrets never passed through the repo.
- Reviewed designs and answered the numbered question lists the AI kept for him.
- Reported what he saw at the PCs (for example, a dummy plug that was not fully seated).

## 7. Reproduce the checks yourself

```bash
bash ansible/tests/run.sh          # all offline tests: Ansible idempotence on a mock, engine, reports
python3 catalog/gen_menu.py --check # the generated kid menu matches the catalog
gh run list --limit 10              # CI history
```
