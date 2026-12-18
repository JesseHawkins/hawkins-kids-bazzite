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

Weather (Open-Meteo, no account; Jesse approved Dec 15): location in local/wall-config.json {"lat": .., "lon": ..}.
Family calendar: the private iCal link in local/secrets/family-calendar.url (never in the repo). Needs the pinned
libraries in admin/wall/requirements.txt (local/venv); without them the wall shows no calendar. Both are cached in
local/cache/ (weather 30 min, calendar 15 min) and a failed fetch keeps the last good copy.
"""
import argparse
import concurrent.futures
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys

import urllib.request

from PIL import Image, ImageDraw, ImageFont

try:
    import icalendar
    import recurring_ical_events
except ImportError:                                       # no venv: the wall works, without the calendar
    icalendar = recurring_ical_events = None

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ansible/filter_plugins"))
import school_calendar  # noqa: E402

PCS = {"leo": "kidpc-leo", "ruby": "kidpc-ruby", "juno": "kidpc-juno"}
LOCAL = ROOT / "local"
CACHE = pathlib.Path(os.environ.get("WALL_CACHE", LOCAL / "cache"))
CONFIG = pathlib.Path(os.environ.get("WALL_CONFIG", LOCAL / "wall-config.json"))
CAL_URL = pathlib.Path(os.environ.get("WALL_CAL_URL", LOCAL / "secrets/family-calendar.url"))
# WMO weather codes (Open-Meteo docs) in a few words
WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog", 51: "Drizzle", 53: "Drizzle",
       55: "Drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
       66: "Freezing rain", 67: "Freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow", 80: "Showers",
       81: "Showers", 82: "Heavy showers", 85: "Snow showers", 86: "Snow showers", 95: "Thunder", 96: "Thunder", 99: "Thunder"}
W, H = 1072, 1448
FONT = "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf"
EMOJI = "/usr/share/fonts/google-noto-emoji-fonts/NotoEmoji-Regular.ttf"   # black and white (Fedora google-noto-emoji-fonts)
BATHTUB = "\U0001F6C1"                                  # Noto draws a bathtub with a shower head
DAY = {"school": "School day", "offday": "No school", "free": "Free day"}


def font(size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, size)


def bath_day(day):
    """Odd-numbered dates are bath days (Jesse, Dec 17): the kids shower that day."""
    return day.day % 2 == 1


def bath_badge(d, x0, x1):
    """Bathtub icon over 'BATH DAY!', centered between x0 (end of the day name) and x1 (start of the temperature).

    Fits in the first header row (y 24 to 140), above the date and the weather words.
    """
    cx, room = (x0 + x1) / 2, x1 - x0 - 40
    size = 40
    while size > 24 and d.textlength("BATH DAY!", font=font(size, True)) > room:
        size -= 2
    words = font(size, True)
    top = 140 - (d.textbbox((0, 0), "BATH DAY!", font=words, anchor="ls")[3] - d.textbbox((0, 0), "BATH DAY!", font=words, anchor="ls")[1])
    try:
        icon = ImageFont.truetype(EMOJI, 76)
        box = d.textbbox((0, 0), BATHTUB, font=icon)
        d.text((cx - (box[0] + box[2]) / 2, top - 8 - box[3]), BATHTUB, font=icon, fill=0)
    except OSError:                                       # no emoji font: the words still show
        pass
    d.text((cx, 140), "BATH DAY!", font=words, fill=0, anchor="ms")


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


def cached(name, max_age, fetch_fn, now):
    """Bytes from local/cache/<name> if younger than max_age s, else fetch_fn(); on a failed fetch the old copy."""
    path = CACHE / name
    try:
        if now.timestamp() - path.stat().st_mtime < max_age:
            return path.read_bytes()
    except OSError:
        pass
    try:
        data = fetch_fn()
        CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        return data
    except Exception as err:  # noqa: BLE001 (network down, bad answer: keep the last copy)
        print("wall: %s fetch failed: %s" % (name, str(err)[:100]), file=sys.stderr)
        try:
            return path.read_bytes()
        except OSError:
            return None


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "kidpc-wall"}), timeout=20) as r:
        return r.read()


def weather(now):
    """('43°', 'Rain, 46° / 38°, rain 80%') or None."""
    try:
        c = json.loads(CONFIG.read_text())
        lat, lon = float(c["lat"]), float(c["lon"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%.2f&longitude=%.2f&current=temperature_2m,weather_code"
           "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max&temperature_unit=fahrenheit"
           "&timezone=America%%2FLos_Angeles&forecast_days=1" % (lat, lon))
    raw = cached("weather.json", 1800, lambda: get(url), now)
    try:
        w = json.loads(raw)
        cur, day = w["current"], w["daily"]
        line = "%s, %d° / %d°" % (WMO.get(cur["weather_code"], "?"), round(day["temperature_2m_max"][0]),
                                  round(day["temperature_2m_min"][0]))
        rain = day.get("precipitation_probability_max", [None])[0]
        if rain:
            line += ", rain %d%%" % rain
        return "%d°" % round(cur["temperature_2m"]), line
    except (TypeError, ValueError, KeyError, IndexError):
        return None


def events(now, limit=4):
    """[(when, title)] for the rest of today and tomorrow, from the family calendar, or []."""
    if icalendar is None:
        return []
    try:
        url = CAL_URL.read_text().strip()
    except OSError:
        return []
    raw = cached("family.ics", 900, lambda: get(url), now)
    if not raw:
        return []
    try:
        cal = icalendar.Calendar.from_ical(raw)
        today = now.date()
        found = recurring_ical_events.of(cal).between(today, today + dt.timedelta(days=2))
    except Exception as err:  # noqa: BLE001 (a bad calendar must not stop the wall)
        print("wall: calendar parse failed: %s" % str(err)[:100], file=sys.stderr)
        return []
    out = []
    for e in found:
        start, end = e["DTSTART"].dt, e.get("DTEND").dt if e.get("DTEND") else None
        title = str(e.get("SUMMARY") or "").strip()
        if not title:
            continue
        if isinstance(start, dt.datetime):
            start = start.astimezone().replace(tzinfo=None) if start.tzinfo else start
            if isinstance(end, dt.datetime):
                end = end.astimezone().replace(tzinfo=None) if end.tzinfo else end
            if (end or start) < now:
                continue
            day, key, when = start.date(), start, clock(start.time())
        else:
            day, key, when = start, dt.datetime.combine(start, dt.time()), "All day"
            if end and end <= today:
                continue
            day = max(day, today)
        if day in (today, today + dt.timedelta(days=1)):
            key = max(key, dt.datetime.combine(day, dt.time()))      # an all-day event that began earlier sorts first today
            out.append((key, "%s %s" % ("Today" if day == today else day.strftime("%a"), when), title))
    out.sort(key=lambda x: x[0])
    return [(w, t) for _, w, t in out[:limit]]


def fit(d, text, f, width):
    """Cut text with '...' so it fits width pixels."""
    if d.textlength(text, font=f) <= width:
        return text
    while text and d.textlength(text + "...", font=f) > width:
        text = text[:-1]
    return text.rstrip() + "..."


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
    wx = weather(now)
    if wx:
        d.text((W - m, 30), wx[0], font=font(96, True), fill=0, anchor="ra")
        d.text((W - m, 150), fit(d, wx[1], font(34), 520), font=font(34), fill=0, anchor="ra")
    if bath_day(now.date()):
        x0 = m + d.textlength(now.strftime("%A"), font=font(84, True))
        x1 = W - m - (d.textlength(wx[0], font=font(96, True)) if wx else 0)
        bath_badge(d, x0, x1)
    nb = next_break("leo", now.date())
    if nb:
        d.text((m, 222), nb, font=font(40), fill=0)
    y = 290
    ev = events(now)
    block = 284 if ev else (H - y - 110) // 3
    for kid in PCS:
        p = data.get(kid)
        d.line([m, y, W - m, y], fill=0, width=3)
        d.text((m, y + 12), kid.capitalize(), font=font(70, True), fill=0)
        if not p:
            d.text((m, y + 110), "PC is off", font=font(52), fill=90)
            y += block
            continue
        d.text((W - m, y + 28), day_label(p), font=font(44), fill=0, anchor="ra")
        if p.get("free"):
            fun, frac = "no limit", 1.0
        else:
            fun, frac = hm(p.get("fun_left", 0)), p.get("fun_left", 0) / max(1, p.get("fun_max") or 1)
        d.text((m, y + 108), "FUN left", font=font(34, True), fill=0)
        d.text((m + 190, y + 88), fun, font=font(76, True), fill=0)
        bar(d, m + 520, y + 104, W - 2 * m - 520, 50, frac)
        d.text((m, y + 182), "PC left", font=font(34, True), fill=0)
        d.text((m + 190, y + 170), hm(p.get("pc_left", 0)), font=font(56), fill=0)
        bar(d, m + 520, y + 180, W - 2 * m - 520, 40, p.get("pc_left", 0) / max(1, p.get("pc_cap") or 1))
        win = p.get("fun_window")
        line = ("FUN hours %s to %s" % tuple(clock(t) for t in win.split("-"))) if win else "No FUN hours today"
        if p.get("bank"):
            line += "   Bank %s" % hm(p["bank"])
        d.text((m, y + 236), line, font=font(36), fill=0)
        y += block
    d.line([m, y, W - m, y], fill=0, width=3)
    if ev:
        y += 18
        col = max(d.textlength(w, font=font(36, True)) for w, _ in ev) + 28
        for when, title in ev:
            d.text((m, y), when, font=font(36, True), fill=0)
            d.text((m + col, y), fit(d, title, font(36), W - 2 * m - col), font=font(36), fill=0)
            y += 50
        y += 4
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
        d.text((m, H - 44), fit(d, foot, font(30), W - 2 * m - 230), font=font(30), fill=0, anchor="ls")
    d.text((W - m, H - 44), "as of " + clock(now.time()), font=font(30), fill=80, anchor="rs")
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
