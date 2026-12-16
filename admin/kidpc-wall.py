#!/usr/bin/env python3
"""Wall display (#101): one e-ink picture of the day for all three kids, for the Kindle on the wall.

Reads each kid's meters from the PC (/var/lib/hawkins-credits/public/<kid>.json, written by the credit
engine every 30 s) and the school calendars, then writes into local/wall/:
  screen.png      1072x1448, 8-bit gray (Kindle Paperwhite 4 portrait)
  api/display     the JSON the TRMNL Kindle client asks for: image_url, filename, refresh_rate
The container in admin/wall/ serves that folder to the Kindle. The timer kidpc-wall.timer runs this every 5 minutes.

Usage: kidpc-wall.py [--out DIR] [--from-json FILE] [--now ISO]
  --from-json FILE   {"leo": {...public json...}, ...} instead of ssh (tests, previews)
Env:   WALL_URL (default http://10.42.67.245:8091), WALL_REFRESH seconds (default 300), WALL_ROTATE degrees (default 0)
"""
import argparse
import concurrent.futures
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ansible/filter_plugins"))
import school_calendar  # noqa: E402

PCS = {"leo": "kidpc-leo", "ruby": "kidpc-ruby", "juno": "kidpc-juno"}
W, H = 1072, 1448
FONT = "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf"
DAY = {"school": "School day", "offday": "No school", "free": "Free day"}


def font(size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, size)


def hm(secs):
    h, m = divmod(max(0, int(secs)) // 60, 60)
    return "%d:%02d" % (h, m)


def clock(t):
    """datetime.time or 'HH:MM' -> '4:15 PM'."""
    if isinstance(t, str):
        t = dt.time(*(int(x) for x in t.split(":")))
    return "%d:%02d %s" % (t.hour % 12 or 12, t.minute, "AM" if t.hour < 12 else "PM")


def fetch(kid):
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "jesse@" + PCS[kid],
                            "cat /var/lib/hawkins-credits/public/%s.json" % kid],
                           capture_output=True, text=True, timeout=20)
        return json.loads(r.stdout)
    except (ValueError, subprocess.TimeoutExpired):
        return None


def next_break(kid, today):
    """'Winter break in 4 days' style line from the kid's school calendar, or None."""
    try:
        _, text = school_calendar.kid_calendar(kid)
        days = school_calendar.off_days(text, today + dt.timedelta(days=1), today + dt.timedelta(days=120))
    except (OSError, ValueError):
        return None
    if not days:
        return None
    first = min(days)                                     # ISO dates sort as dates
    d, what = dt.date.fromisoformat(first), days[first].strip() or "no school"
    n = (d - today).days
    what = "No school" if what == "no school" else what[0].upper() + what[1:]
    return "%s %s" % (what, "tomorrow" if n == 1 else "in %d days (%s)" % (n, d.strftime("%a %b %-d")))


def day_label(p):
    if p.get("free"):
        return "Free day"
    label = DAY.get(p.get("day"), p.get("day") or "")
    reason = (p.get("reason") or "").replace("no school: ", "")
    if reason and reason not in ("school day", "weekend", "free day"):
        label = reason[0].upper() + reason[1:]
    return label


def bar(d, x, y, w, h, frac):
    d.rectangle([x, y, x + w, y + h], outline=0, width=4)
    fill = int((w - 12) * max(0.0, min(1.0, frac)))
    if fill > 0:
        d.rectangle([x + 6, y + 6, x + 6 + fill, y + h - 6], fill=0)


def render(data, now):
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    m = 48
    d.text((m, 36), now.strftime("%A"), font=font(84, True), fill=0)
    d.text((m, 136), now.strftime("%B %-d"), font=font(60), fill=0)
    d.text((W - m, 150), "as of " + clock(now.time()), font=font(34), fill=80, anchor="ra")
    nb = next_break("leo", now.date())
    if nb:
        d.text((m, 222), nb, font=font(40), fill=0)
    y = 290
    block = (H - y - 110) // 3
    for kid in PCS:
        p = data.get(kid)
        d.line([m, y, W - m, y], fill=0, width=3)
        d.text((m, y + 18), kid.capitalize(), font=font(70, True), fill=0)
        if not p:
            d.text((m, y + 120), "PC is off", font=font(52), fill=90)
            y += block
            continue
        d.text((W - m, y + 34), day_label(p), font=font(44), fill=0, anchor="ra")
        if p.get("free"):
            fun, frac = "no limit", 1.0
        else:
            fun, frac = hm(p.get("fun_left", 0)), p.get("fun_left", 0) / max(1, p.get("fun_max") or 1)
        d.text((m, y + 112), "FUN", font=font(40), fill=0)
        d.text((m + 190, y + 96), fun, font=font(76, True), fill=0)
        bar(d, m + 520, y + 112, W - 2 * m - 520, 50, frac)
        d.text((m, y + 196), "PC", font=font(40), fill=0)
        d.text((m + 190, y + 186), hm(p.get("pc_left", 0)), font=font(56), fill=0)
        bar(d, m + 520, y + 196, W - 2 * m - 520, 40, p.get("pc_left", 0) / max(1, p.get("pc_cap") or 1))
        win = p.get("fun_window")
        line = ("FUN hours %s to %s" % tuple(clock(t) for t in win.split("-"))) if win else "No FUN hours today"
        if p.get("bank"):
            line += "   Bank %s" % hm(p["bank"])
        d.text((m, y + 262), line, font=font(36), fill=0)
        y += block
    d.line([m, y, W - m, y], fill=0, width=3)
    sales = []
    for p in data.values():
        for s in (p or {}).get("sales") or []:
            if s.get("note") and s["note"] not in sales:
                sales.append(s["note"])
    modes = {(p or {}).get("mode") for p in data.values() if p}
    foot = ("On sale: " + ", ".join(sales)) if sales else ""
    if modes and modes <= {"observe"}:
        foot = "Counting only. Limits start with the family plan."
    if foot:
        d.text((m, y + 30), foot[:60], font=font(36), fill=0)
    return img


def write(img, out, now):
    out = pathlib.Path(out)
    (out / "api").mkdir(parents=True, exist_ok=True)
    rot = int(os.environ.get("WALL_ROTATE", "0"))
    if rot:
        img = img.rotate(rot, expand=True)
    tmp = out / "screen.png.tmp"
    img.save(tmp, format="PNG", optimize=True)
    os.replace(tmp, out / "screen.png")
    url = os.environ.get("WALL_URL", "http://10.42.67.245:8091").rstrip("/")
    name = "screen-%s" % now.strftime("%Y%m%d%H%M")
    disp = {"status": 0, "image_url": "%s/screen.png?v=%s" % (url, now.strftime("%Y%m%d%H%M")),
            "filename": name, "refresh_rate": int(os.environ.get("WALL_REFRESH", "300"))}
    tmp = out / "api" / "display.tmp"
    # Compact JSON: the Kindle client parses it with sed and needs no space after the colons.
    tmp.write_text(json.dumps(disp, separators=(",", ":")) + "\n")
    os.replace(tmp, out / "api" / "display")
    return disp


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "local/wall"))
    ap.add_argument("--from-json")
    ap.add_argument("--now")
    a = ap.parse_args(argv)
    now = dt.datetime.fromisoformat(a.now) if a.now else dt.datetime.now()
    if a.from_json:
        data = json.loads(pathlib.Path(a.from_json).read_text())
    else:
        with concurrent.futures.ThreadPoolExecutor(3) as ex:
            data = dict(zip(PCS, ex.map(fetch, PCS)))
    data = {k: (v if v and v.get("date") == now.date().isoformat() else None) for k, v in data.items()}
    disp = write(render(data, now), a.out, now)
    print("wall: %s (%s)" % (disp["filename"], ", ".join(k for k, v in data.items() if v) or "no PCs"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
