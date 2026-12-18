# Parent cheat sheet: fun credits

DRAFT. For Jesse and Angela. The kids' rules are in `docs/family-screen-plan.md`.

## On your phone (ntfy app)

Subscribe to two topics: **kidpcs** (alerts and replies) and **kidpcs-ctl** (where you type).
Type a command in **kidpcs-ctl**. The reply comes on **kidpcs** in a few seconds, so you both see it.

| Type | Does |
| --- | --- |
| `status` | FUN left, PC TIME left and bank for each kid |
| `+30 leo` | 30 min of FUN to Leo's bank (`all` for every kid). Up to 240 min |
| `award ruby 15 Cleaned her room` | the same, with a note the kid sees |
| `sick leo` | sick day today: no-school rules for that kid only |
| `free all` | no FUN limit today (PC hours still hold) |
| `offday all snow day` | snow day: no-school rules for everyone; the note shows on the kids' screens |
| `school juno tomorrow` | school rules even if the calendar says no school |
| `clear leo` | undo a day you set |
| `no leo` | answer an ask with no (the kid gets a kind notice) |
| `apply 2` | start sale 2 from Sunday's weekly report (the report's Apply buttons send this) |
| `tq approve 12` / `tq reject 12` | a chore tick from TidyQuest (the chore message's buttons send this) |

Days take `today` (default), `tomorrow` or a date like `2027-01-05`.

## When a kid asks for more

You get "Leo asks for more FUN" with the reason, FUN left and bank, and three buttons:
**+15 min**, **+30 min**, **No**. One tap. The other parent sees the answer on kidpcs.
Kids can ask 2 times a day. Awards go to the bank: never past the daily most (2 h school day, 4 h other days).

## When a kid ticks a chore (TidyQuest)

You get "Juno did: Put away backpack" with the room and the FUN minutes it is worth, and two buttons:
**Approve +5** and **Reject**. Approve adds the minutes to the kid's bank at once and the kid sees it.
Reject un-ticks the chore; the kid gets a notice that stays on the screen until clicked.
After a tap the message changes to "Approved" or "Rejected", so the other parent sees it is done.
Past 10 ticks in 5 minutes you get one group message with **Approve all** and **Reject all**.
You can also approve in the TidyQuest app; the FUN still follows.

## Sunday weekly report

Sundays at 6 PM on kidpcs: each kid's week, and up to 3 sales to try. Tap Apply on the ones you want.
The full text is also on homelab in `local/reports/`.

## Alerts on kidpcs, and what to do

| Alert | Means | Do |
| --- | --- | --- |
| blocked site outside game time | a kid tried a game or social site | nothing now; talk later if it repeats |
| gambling, proxy, VPN | tried to get around the filter | talk the same day |
| Firefox policy restored | the browser settings were changed; the PC put them back | talk the same day |
| game closed by Timekpr | game time ended or a game started outside game time | nothing |
| activity watcher down | the PC restarted it; until then an open browser counts as FUN | nothing; tell Claude if it repeats |
| screen-time engine stopped | meters and limits are not counted on that PC | tell Claude |

## Screenshots when a rule is broken

On a gambling, proxy or VPN site, a VPN in Firefox, or a changed browser policy, the PC saves one picture of the
screen (only if the screen is unlocked; at most one each 2 minutes). The alert then says "Screenshot saved".
Look at them on homelab: `python3 admin/kidpc-evidence.py leo` (or `all`), then open `local/evidence/`.
The PC deletes them after 7 days. Never on a timer, never for game sites outside game hours.

## Rules we agreed on (Dec 14)

- School day: FUN 1 h (2 h with the bank), PC TIME 4 h. Other days: FUN 3 h (4 h), PC TIME 6 h.
- All games spend FUN. Sales are picked by you; Claude suggests some each week.
- Penalties are built but off. First we talk; only after we agree they start.
- Nothing limits the kids until the family meeting agrees to the plan.

## Switch on after the family meeting (Claude does it)

1. `credits_mode: enforce` and `credits_kid_ui: true` in `ansible/group_vars/kidpcs.yml`.
2. `ansible-playbook credits.yml`: limits, notices, desktop icon, asks.
3. Check each PC with `python3 admin/kidpc-credits.py status`.
To stop: set them back and run the playbook again.
