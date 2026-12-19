# Architecture

How the parts fit together. For the reasons behind each choice, see the dated sections in
[`plan.md`](plan.md). For the rules of the credit system, see [`credits-design.md`](credits-design.md).

## 1. The three layers

| Layer | Holds | Changed by | Reaches the PCs |
| --- | --- | --- | --- |
| **Image** (`recipes/`, `files/`, `catalog/`) | OS, packages, Flatpak apps, kid menu, system defaults, lock-downs | Pull request, green build | Nightly: staged at 22:00, booted at 22:50. Or now: `admin/kidpc-sync.sh` |
| **Ansible** (`ansible/`) | Per-PC and per-kid state: Timekpr limits, credit engine, Firefox policy, guard, desktop tidy-up | `ansible-playbook` from homelab | At once, idempotent (second run `changed=0`) |
| **Homelab** (`admin/`) | Parent tools, DNS rules, reports, phone commands, wall display | `git pull` in the main clone | User timers on homelab |

Secrets live in none of them. They stay in `local/secrets/` on homelab (gitignored), and the
playbooks read them at run time.

```mermaid
flowchart TB
  subgraph GitHub
    direction LR
    PR[Pull request] --> CI[Checks + image build]
    CI -->|merge to main| BUILD[BlueBuild image<br/>signed with cosign]
    BUILD --> GHCR[(ghcr.io<br/>hawkins-kids-bazzite)]
  end
  subgraph Homelab["Homelab (Fedora 45)"]
    direction LR
    CLONE[Repo clone<br/>admin/ timers] --> ANS[Ansible playbooks]
    CLONE --> DNS[AdGuard rules<br/>per kid IP]
    CLONE --> NTFY[ntfy topics<br/>alerts + commands]
  end
  subgraph PCs["Kid PCs x3 (Bazzite KDE)"]
    direction LR
    UUPD[uupd 22:00<br/>stage image] --> REBOOT[22:50 reboot<br/>new image]
    ENGINE[Credit engine<br/>every 30 s] --> TK[Timekpr-nExT<br/>enforces]
    AW[ActivityWatch<br/>window, idle, tab URL] --> ENGINE
  end
  GHCR --> UUPD
  ANS -->|SSH| ENGINE
  ANS -->|SSH| TK
  DNS -->|DNS answers| PCs
  ENGINE -->|alerts| NTFY
  NTFY -->|parent phones| PARENTS((Parents))
  PARENTS -->|awards, sick day, approvals| NTFY
```

## 2. One minute on a kid PC

The credit engine (`ansible/files/hawkins-credits.py`) runs as root every 30 seconds. It measures,
then lets Timekpr enforce. Timekpr already locks sessions and closes games reliably, so the engine
only sets its balances.

```mermaid
sequenceDiagram
  participant AW as awatcher + aw-watcher-web
  participant E as hawkins-credits (root)
  participant T as Timekpr-nExT
  participant K as Kid session
  participant H as Homelab (ntfy, AdGuard)
  E->>AW: focused window, idle, Firefox tab URL
  E->>E: classify the minute: FUN, PC TIME, sale rate, idle
  E->>E: ledger: base, bank, spent, debt
  E->>T: set time left and PlayTime left
  alt 15, 5 or 1 minute left
    E->>K: notice (centered over full-screen games)
  end
  alt FUN at 0
    E->>K: "save now", then 2 minutes
    T->>K: closes the game
    H->>H: kidpc-webgames blocks YouTube and web games for this kid
  end
  E->>H: state for parent tools and the weekly report
```

What counts as FUN: a running game process (focused or not), or Firefox in front on a FUN site.
Idle for 3 minutes or locked: nothing counts, except a running game.

## 3. Parent controls from the phone

```mermaid
flowchart LR
  P((Parent phone)) -->|typed command or button| CTL[ntfy topic kidpcs-ctl]
  CTL --> L[kidpc-ctl.service<br/>homelab listener]
  L --> J[(local/credits/*.json)]
  J -->|every 5 min, SSH| PC[credits.json on each PC]
  TQ[TidyQuest chore ticks] --> B[kidpc-tidyquest bridge]
  B -->|approval with buttons| A[ntfy topic kidpcs]
  A --> P
  PC -->|warnings, games closed, bypass tries| A
```

Parents can award FUN (+15, +30, +60), approve or deny an ask for more, declare a sick day or free
day, and run sales. The ledger itself lives on each PC, so it keeps working when homelab or the
network is down.

## 4. Web filtering

- The PCs use AdGuard Home on the LAN only (DNS-over-HTTPS is off and locked in the Firefox policy).
- `kidpc-webgames` (every minute) writes a managed section of AdGuard rules per kid IP. Web games
  and YouTube resolve only inside the FUN window and only while the kid has FUN left.
- uBlock Origin (forced by policy) hides YouTube Shorts and ads; YouTube Restricted Mode is on in DNS.
- `kidpc-infractions` (every 2 minutes) reads the query log of both AdGuard servers. A blocked
  lookup of a listed site alerts the parents on ntfy, at most once an hour per site and kid.
- `hawkins-guard` (every minute, on each PC) restores the Firefox policy if anything changes it,
  and alerts on a Firefox VPN or Mozilla account sign-in.

## 5. Updates and maintenance

```mermaid
flowchart TB
  M[Merge to main] --> B[GitHub Actions: BlueBuild<br/>on top of ghcr.io/ublue-os/bazzite:stable]
  N[06:00 UTC nightly] --> B
  B --> S[Signed image on ghcr.io]
  S --> U[22:00 uupd on each PC<br/>stage image + Flatpaks]
  U --> R{22:50 reboot check}
  R -->|screen locked, no hold, uupd done| RB[Reboot into new image]
  R -->|someone is using the PC| SK[Skip, log the reason]
  RB --> OLD[Previous image kept<br/>for rollback]
```

- The PCs follow the signed image (`ostree-image-signed`). A bad build is one `rpm-ostree rollback` away.
- `/usr` is read-only. Files a package puts under `/var` reach a PC only on a fresh install, so the
  image ships factory copies plus `tmpfiles.d`. Config a daemon rewrites in `/etc` is Ansible's job.
- `bootloader-update.service` is skipped while bootupd has nothing to install. The firmware lacks
  the Microsoft UEFI CA 2023 certificate ([#133](https://github.com/JesseHawkins/hawkins-kids-bazzite/issues/133)).

## 6. Hardware

Three identical HP ProDesk 600 G3 SFF desktops (BIOS P07 02.47), 512 GB NVMe plus 1 TB HDD.
Each has a dummy HDMI display plug so remote desktop and screenshots work with the monitor off;
`hawkins-dummy-display` turns the plug off whenever a real monitor is connected, so the login
screen, games and messages always land on the monitor.

## 7. Data and privacy

| Data | Where | Leaves the house |
| --- | --- | --- |
| Activity (windows, idle, tab URLs) | Each PC, ActivityWatch | No |
| Ledger, day files, logs | Each PC, `/var/lib/hawkins-credits/` | No |
| Parent inputs, usage history, reports | Homelab, `local/` (gitignored) | No |
| Alerts | ntfy on the family NAS | No (self-hosted) |
| Code, docs, image | GitHub, ghcr.io (public) | Yes: no secrets, no kid data |

The repo is public by design. A full-history secret scan (gitleaks) runs in CI on every pull request.
