# Fun credits: design (Dec 14, 2026)

Source of truth for the credit system (milestone M9). Decisions come from Jesse's answers on Dec 14.
Status and lessons go to `docs/plan.md` as usual.

## 1. What we are trying to do

The PCs are for exploring, making and learning first. Games and videos keep it fun. The kids can
see their own limits and earn more. Parents stay in control without watching all day, and change
the rules from data, not gut feel. The family leans liberal; the system makes the limits hold.

Evidence that started it (from `admin/kidpc-usage-snapshot.py`, #89):
- Sat Dec 12, Leo: PC session 09:00 to 20:00 with no idle time; games 09:09 to 19:30, closed only
  by the end of the window. The window was the only limit: a 10-hour window allowed a 9-hour day.
- Leo's YouTube grew to 2 to 3 hours a day on top of games (Dec 11 to 14).
- Leo looks for game sites the list does not know yet (Happy Wheels, 9 minutes after taming.io
  was blocked, Dec 14).
- Winter break (Dec 19 to Jan 3) runs on the out-of-school schedule: 16 days with 10-hour game windows.

## 2. What the research says (and how it shaped the rules)

- Gaming up to 1 to 2 h/day shows no harm and some cognitive benefit. Above about 3 h/day the
  ABCD study links it to more attention problems; 5+ h/day doubles poor wellbeing. Studies are
  mostly correlational and effects are small. Rules: base 3 h on break days, cap 4 h.
- AAP (updated 2026) moved from fixed caps to quality and displacement: protect sleep, movement,
  play and family time; turn off autoplay. Rules: a total PC-time cap, PC hours end at 20:00.
- Rules work better when kids understand them and see them as fair (autonomy-supportive style,
  self-determination theory). Rules: kids see their meters, the rules are written in a one-page
  plan, a notice explains each block.
- Token economies work well at ages 5 to 11 when consistent. Paying for things a child already
  loves can lower interest in them. Rules: parents award credits for effort (chores, outdoor
  time, practice), not for reading or building.

Sources: AAP Family Media Plan and "Helping kids thrive in a digital world" (healthychildren.org);
ABCD gaming studies (JAMA Netw Open 2022; PMC13484451); parental mediation studies (BMC Public
Health 2015; Valkenburg et al.); token economy meta-analysis K-5 (PubMed 34784784).

## 3. Rules (Jesse, Dec 14)

| | Break, weekend, holiday, sick day | School day |
| --- | --- | --- |
| FUN base per day | 3 h | 1 h |
| FUN max per day (base + earned) | 4 h | 2 h |
| PC TIME cap per day (everything) | 6 h | 4 h |
| When FUN can be spent | 09:30 to 19:30 | 16:15 to 19:30 (Wed 14:15) |
| PC hours | 08:30 to 20:00 | 07:30 to 20:00 |

- Two meters. FUN: games (Steam, Minecraft, Lutris), YouTube, web games. PC TIME: everything on
  the PC, FUN included. Creative and school tools use PC TIME only.
- All games spend FUN, "educational" games too. Parents run weekly sales: chosen apps, sites or
  tasks cost less (example: story plus drawing at 50% PC TIME; Factorio at 75% FUN). Claude
  suggests sales each week from usage and from apps nobody opens.
- Earning: Jesse or Angela award FUN from the phone (+15, +30, +60). Awards go to a bank; the kid
  spends the bank after the base, never past the daily FUN max. Bank limit 3 h.
- Kids can ask for more on the PC; a parent approves or denies on the phone.
- Running out: notices at 15, 5 and 1 minute left; at 0 a "save now" notice and 2 more minutes,
  then the game closes and YouTube and web games stop resolving.
- Bypass tries (blocked game site, Firefox VPN, policy tamper): the kid gets a notice that says
  why; parents get an alert. Penalties (-N FUN) are built but off until the family has talked it
  through.
- Calendar: US holidays and school breaks preloaded; parents add special days ahead of time.
  From the phone: free day (no FUN limit, PC hours still hold), bonus, and sick day for one kid
  (that kid gets the weekend schedule that day). The weekly report counts sick days per kid.
- Scope: the three PCs. Phones, tablets, consoles and TV stay with the parents.

## 4. How it works

```
 kid PC (each)                                      homelab
 ┌──────────────────────────────────────┐           ┌────────────────────────────────────┐
 │ awatcher (kid session): window, idle │           │ control listener (ntfy kidpcs-ctl)  │
 │ aw-watcher-web (Firefox): tab URL    │           │  awards, approvals, sick/free days, │
 │            │                         │  ssh push │  sales -> local/credits/*.json      │
 │ hawkins-credits (root, every 30 s) <─┼───────────┤  pushes rules+calendar+awards to PCs│
 │  classify minute: FUN / PC / sale    │           │                                     │
 │  ledger: base, bank, spent, debt     │  ssh read │ kidpc-webgames (1 min): kids with   │
 │  drives Timekpr: time left,          ├───────────┼> FUN empty or outside window get the│
 │   PlayTime left (Timekpr enforces)   │           │  [block] list + YouTube in AdGuard  │
 │  notices to the kid (notify-send)    │           │ kidpc-infractions: alerts + kid     │
 │  "My Screen Time" page (localhost)   │           │  notice on bypass tries             │
 │  state.json, events.jsonl            │           │ usage snapshot (nightly), weekly    │
 └──────────────────────────────────────┘           │  report with sale suggestions (Sun) │
                                                    └────────────────────────────────────┘
 Jesse/Angela phones: ntfy topic kidpcs (alerts with buttons), typed commands to kidpcs-ctl.
```

Why this shape:
- Timekpr stays the enforcer. It already closes games and locks sessions, proven on the PCs, with
  warnings the kids know. The credit engine only sets its balances.
- The ledger lives on each kid's PC, where the time is spent. It works when homelab or the
  network is down. Parent inputs live on homelab, one place for both parents, pushed to the PCs.
- Measurement is ActivityWatch (awatcher plus aw-watcher-web), off the shelf and open data.
  Built from source at a pinned tag (no release attestations exist for v0.4.0).
- A minute counts as FUN when a game process runs (focused or not: an open game costs time),
  or when the focused window is Firefox on a FUN site. Idle (3 min no input) or locked: nothing
  counts, except a running game.

## 5. Where systems like this fail, and the answer here

| Failure | Answer |
| --- | --- |
| Rules nobody understands; surprise cut-offs cause fights | One-page plan, family meeting, meters always visible, 15/5/1 min notices, 2 min save grace |
| Parent fatigue: too many alerts, approvals all day | Alerts grouped; kid requests limited to 2 a day; awards are one tap; weekly report instead of live watching |
| No way to handle real life (sick, guests, holidays) | Calendar, sick day, free day, bonus, all from the phone |
| Rules dropped over a long break | Break rules set before Dec 19; trial Dec 17 to 18 |
| Arms race with a techy kid | Fail closed: if the watcher stops, games still cost FUN (process based) and the guard restarts the watcher and alerts; admin rights stay with Jesse; DNS bypass closed (#90); bypass tries get a notice, not silence |
| "Everything is educational" | All games spend FUN; parents choose sales, not kids |
| Measuring time, not quality | Report shows what the time went to; sales steer toward Khan Academy, making things |
| Data without decisions | Weekly report ends with 2 to 3 proposed changes and one-tap sale buttons |
| Parents disagree | Both parents get the same alerts and buttons; the plan is written down |
| System breaks during break, nobody notices | Health checks: engine heartbeat to homelab, alert if a PC stops reporting while on |

## 6. Delivery plan

| Date | What | Done when |
| --- | --- | --- |
| Dec 15 | awatcher and aw-watcher-web on all PCs (also better data now); DNS bypass closed (#90) | Leo's focused app and tab URL show per minute; `dig @1.1.1.1` fails on the PCs |
| Dec 15-16 | Credit engine with Timekpr control, notices, kid page; homelab listener; calendar with holidays; FUN-empty DNS block | Leo test account passes the scenario list (section 7) |
| Dec 16 | One-page Family Screen Plan; parent cheat sheet | Jesse approves the text |
| Dec 17-18 | Trial on all three PCs, real rules | No unfair cut-off; daily check by Claude |
| Dec 19 | Break starts with credits | |
| Dec 20 (Sun) | First weekly report with sale suggestions | Report reaches Jesse and Angela |
| After break | Parent web panel, desktop widget, penalties switch, Grafana (#36) | |

## 7. Test scenarios (QA)

Run on leo with a test account before the kids see it:
1. Game runs: FUN and PC TIME go down 1:1; Timekpr PlayTime matches FUN.
2. YouTube focused: FUN down; YouTube in a background window: FUN not down, PC TIME down.
3. Creative app (Sweet Home 3D): PC TIME only. On sale at 50%: half.
4. FUN reaches 0 in a game: notices at 15/5/1, save notice, game closes 2 minutes later.
5. FUN 0: YouTube and web games stop resolving within 2 minutes; school sites work.
6. Award +30 from the phone: bank +30, widget shows it, spend after base.
7. Daily max: awards cannot push FUN past 4 h (break) or 2 h (school).
8. Sick day for one kid: that kid gets the weekend rules, the others do not.
9. Holiday from the calendar: weekend rules for all.
10. Homelab down: PC keeps counting and enforcing; awards arrive later.
11. Kill awatcher as the kid: guard restarts it, parents alerted, games still cost FUN.
12. Reboot mid-day: ledger keeps its values.
13. Guest account: same rules, own ledger.
14. Bypass try (blocked site): kid notice and parent alert; no penalty while penalties are off.
