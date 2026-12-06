#!/usr/bin/env python3
"""Print-ready wall schedule for the kids (black and white, large type, 2nd-grade wording).

Reads the times from ansible/group_vars/kidpcs.yml so the sheet never disagrees with the PCs.
Writes docs/house-schedule.html. Make the PDF with headless Chrome:

  python3 admin/make-schedule-sheet.py
  google-chrome --headless --no-pdf-header-footer --print-to-pdf=docs/house-schedule.pdf docs/house-schedule.html
"""
import html
import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
VARS = ROOT / "ansible/group_vars/kidpcs.yml"
OUT = ROOT / "docs/house-schedule.html"

AXIS_START, AXIS_END = 7 * 60, 20 * 60  # the bar shows 7 AM to 8 PM
DAYS = {1: "MON", 2: "TUE", 3: "WED", 4: "THU", 5: "FRI", 6: "SAT", 7: "SUN"}


def mins(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[2:])


def window(text):
    a, b = text.split("-")
    return mins(a), mins(b)


def clock(m):
    h, mi = divmod(m, 60)
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return "%d:%02d %s" % (h12, mi, suffix) if mi else "%d %s" % (h12, suffix)


def pct(m):
    return 100.0 * (m - AXIS_START) / (AXIS_END - AXIS_START)


def row(day, hours, game):
    h0, h1 = window(hours)
    g0, g1 = window(game)
    return """
    <div class="row">
      <div class="day">%s</div>
      <div class="chart">
        <div class="bar pc" style="left:%.2f%%;width:%.2f%%"></div>
        <div class="bar game" style="left:%.2f%%;width:%.2f%%"></div>
      </div>
      <div class="words">
        <div><span class="tag">COMPUTER</span> %s to %s</div>
        <div><span class="tag g">GAMES</span> %s to %s</div>
      </div>
    </div>""" % (
        DAYS[day],
        pct(h0), pct(h1) - pct(h0),
        pct(g0), pct(g1) - pct(g0),
        clock(h0), clock(h1), clock(g0), clock(g1),
    )


def axis():
    ticks = []
    for h in range(AXIS_START // 60, AXIS_END // 60 + 1):
        label = "%d" % (h % 12 or 12)
        ticks.append('<span style="left:%.2f%%">%s</span>' % (pct(h * 60), label))
    return '<div class="axis">%s</div>' % "".join(ticks)


def main():
    cfg = yaml.safe_load(VARS.read_text())
    sets = cfg["timekpr_schedule_sets"]
    school = sets["in_school"]
    brk = sets["out_of_school"]

    school_rows = "".join(row(d, school[d]["hours"], school[d]["game"]) for d in range(1, 8))
    # One line for no-school days; only claim it if all seven days match.
    break_set = {(v["hours"], v["game"]) for v in brk.values()}
    if len(break_set) == 1:
        h, g = next(iter(break_set))
        h0, h1 = window(h)
        g0, g1 = window(g)
        break_text = "No school days: COMPUTER %s to %s. GAMES %s to %s." % (clock(h0), clock(h1), clock(g0), clock(g1))
    else:
        break_text = "No school days: ask a grown-up."

    page = TEMPLATE.format(
        rows=school_rows,
        axis=axis(),
        break_text=html.escape(break_text),
    )
    OUT.write_text(page)
    print("wrote", OUT)


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Our Computer Schedule</title>
<style>
  @page {{ size: letter landscape; margin: 0.25in; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: "Comic Neue", "Comic Sans MS", "Chalkboard SE", "DejaVu Sans", sans-serif;
         color: #000; margin: 0; zoom: 0.93; }}
  .page {{ border: 6px double #000; border-radius: 22px; padding: 14px 22px 10px; }}
  h1 {{ font-size: 40px; margin: 0; text-align: center; letter-spacing: 1px; }}
  .sub {{ text-align: center; font-size: 19px; margin: 2px 0 8px; }}
  .key {{ display: flex; justify-content: center; gap: 36px; font-size: 20px; font-weight: bold; margin-bottom: 6px; }}
  .key span.swatch {{ display: inline-block; width: 70px; height: 20px; border: 3px solid #000;
                     vertical-align: middle; margin-right: 8px; }}
  .swatch.pc {{ background: repeating-linear-gradient(45deg, #000 0 2px, #fff 2px 8px); }}
  .swatch.game {{ background: #000; }}
  .grid {{ display: grid; grid-template-columns: 100px 1fr 310px; column-gap: 12px; align-items: center; }}
  .head {{ display: contents; }}
  .axis {{ position: relative; height: 26px; white-space: nowrap; grid-column: 2; font-size: 17px; font-weight: bold; }}
  .axis span {{ position: absolute; transform: translateX(-50%); }}
  .axiscap {{ grid-column: 3; font-size: 14px; line-height: 1.1; }}
  .row {{ display: contents; }}
  .day {{ font-size: 34px; font-weight: bold; border: 3px solid #000; border-radius: 12px;
         text-align: center; padding: 2px 0; margin: 5px 0; }}
  .chart {{ position: relative; height: 42px; border: 3px solid #000; border-radius: 8px; margin: 6px 0;
           background: repeating-linear-gradient(90deg, transparent 0 calc(7.6923% - 1px), #bbb calc(7.6923% - 1px) 7.6923%); }}
  .bar {{ position: absolute; top: 0; bottom: 0; }}
  .bar.pc {{ background: repeating-linear-gradient(45deg, #000 0 2px, #fff 2px 8px);
            border-left: 4px solid #000; border-right: 4px solid #000; }}
  .bar.game {{ background: #000; top: 9px; bottom: 9px; border-radius: 6px; }}
  .words {{ font-size: 20px; line-height: 1.3; }}
  .tag {{ display: inline-block; min-width: 100px; font-weight: bold; border: 2px solid #000;
         border-radius: 6px; padding: 0 5px; margin-right: 4px; font-size: 14px; text-align: center; }}
  .tag.g {{ background: #000; color: #fff; }}
  .rules {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-top: 12px; }}
  .rule {{ border: 3px solid #000; border-radius: 14px; padding: 8px 10px; font-size: 18px; line-height: 1.2; text-align: center; }}
  .rule b {{ display: block; font-size: 21px; }}
  .break {{ text-align: center; font-size: 19px; font-weight: bold; margin-top: 8px;
           border-top: 3px dashed #000; padding-top: 6px; }}
</style>
</head>
<body>
<div class="page">
  <h1>&#9733; OUR COMPUTER TIMES &#9733;</h1>
  <div class="sub">Look at your day. Find the bar. That is when you can play!</div>
  <div class="key">
    <div><span class="swatch pc"></span>COMPUTER is on (school work, writing, web)</div>
    <div><span class="swatch game"></span>GAMES are on</div>
  </div>
  <div class="grid">
    <div></div>{axis}<div class="axiscap">Numbers are hours.<br>7 = morning, 12 = noon, 8 = night.</div>
    {rows}
  </div>
  <div class="rules">
    <div class="rule"><b>1. Save!</b>The computer tells you when time is almost up. Save your work.</div>
    <div class="rule"><b>2. Games stop</b>When game time ends, your game closes by itself.</div>
    <div class="rule"><b>3. 8 PM</b>The computer locks at 8 PM. See you tomorrow!</div>
    <div class="rule"><b>4. Ask</b>Want more time? Ask a grown-up first.</div>
  </div>
  <div class="break">{break_text}</div>
</div>
</body>
</html>
"""

if __name__ == "__main__":
    main()
