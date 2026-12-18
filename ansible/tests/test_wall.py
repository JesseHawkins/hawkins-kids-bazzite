"""Offline test of admin/kidpc-wall.py (#101). Run: python3 -I ansible/tests/test_wall.py"""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import tempfile

HERE = pathlib.Path(__file__).resolve().parents[2]
os.environ.setdefault("HAWKINS_CALENDARS", str(HERE / "ansible/calendars.example"))
_t = tempfile.mkdtemp()
os.environ.update(WALL_CACHE=os.path.join(_t, "cache"), WALL_CONFIG=os.path.join(_t, "none.json"),
                  WALL_CAL_URL=os.path.join(_t, "none.url"))   # no network, no real calendar in tests
loader = importlib.machinery.SourceFileLoader("wall", str(HERE / "admin/kidpc-wall.py"))
spec = importlib.util.spec_from_loader("wall", loader)
wall = importlib.util.module_from_spec(spec)
loader.exec_module(wall)
from PIL import Image  # noqa: E402

P = {"date": "2026-12-15", "day": "offday", "reason": "sick day", "free": False, "fun_left": 2940, "fun_max": 14400,
     "pc_left": 12420, "pc_cap": 21600, "bank": 900, "fun_window": "09:30-19:30", "mode": "observe", "sales": []}
assert wall.day_label(P) == "Sick day"
assert wall.day_label(dict(P, day="school", reason="school day")) == "School day"
assert wall.day_label(dict(P, reason="no school: snow day")) == "Snow day"
assert wall.day_label(dict(P, free=True)) == "Free day"
assert wall.clock("16:15") == "4:15 PM" and wall.hm(2940) == "0:49"

with tempfile.TemporaryDirectory() as d:
    src = pathlib.Path(d, "in.json")
    src.write_text(json.dumps({"leo": P, "ruby": dict(P, date="2026-12-14"), "juno": dict(P, free=True, mode="enforce",
                               sales=[{"note": "Drawing apps"}])}))
    out = pathlib.Path(d, "out")
    assert wall.main(["--from-json", str(src), "--out", str(out), "--now", "2026-12-15T14:05"]) == 0
    img = Image.open(out / "screen.png")
    assert img.size == (1072, 1448) and img.mode == "L", (img.size, img.mode)
    disp = json.loads((out / "api/display").read_text())
    assert disp["status"] == 0 and disp["filename"] == "screen-202612151405", disp
    assert disp["image_url"].endswith("/screen.png?v=202612151405") and isinstance(disp["refresh_rate"], int), disp
    os.environ["WALL_ROTATE"] = "90"
    wall.main(["--from-json", str(src), "--out", str(out), "--now", "2026-12-15T14:10"])
    assert Image.open(out / "screen.png").size == (1448, 1072)

# bath day (#142): odd dates show the badge between the day name and the weather, even dates do not
import datetime as dt  # noqa: E402
assert wall.bath_day(dt.date(2026, 12, 17)) and wall.bath_day(dt.date(2026, 12, 31)) and wall.bath_day(dt.date(2027, 1, 1))
assert not wall.bath_day(dt.date(2026, 12, 18)) and not wall.bath_day(dt.date(2026, 12, 30))
with tempfile.TemporaryDirectory() as d:
    src = pathlib.Path(d, "in.json")
    def badge_ink(day):
        src.write_text(json.dumps({k: dict(P, date=day) for k in ("leo", "ruby", "juno")}))
        wall.main(["--from-json", str(src), "--out", d, "--now", day + "T15:00"])
        img = Image.open(pathlib.Path(d, "screen.png"))
        if img.size != (1072, 1448):
            img = img.rotate(-90, expand=True)
        box = img.crop((600, 20, 760, 145))             # between "Wednesday" (ends x 590) and the weather column
        return sum(box.histogram()[:128])
    assert badge_ink("2026-12-23") > 500, "Wednesday Dec 23 must show the badge"
    assert badge_ink("2026-12-24") == 0, "Thursday Dec 24 must not"

# weather: from a fresh cached Open-Meteo answer (no network)
import datetime as dt  # noqa: E402
now = dt.datetime(2026, 12, 15, 14, 5)
assert wall.weather(now) is None, "no location, no weather"
cfg = pathlib.Path(_t, "cfg.json"); cfg.write_text('{"lat": 47.5, "lon": -122.0}')
wall.CONFIG = cfg
os.makedirs(wall.CACHE, exist_ok=True)
pathlib.Path(wall.CACHE, "weather.json").write_text(json.dumps({"current": {"temperature_2m": 42.4, "weather_code": 63},
    "daily": {"temperature_2m_max": [47.6], "temperature_2m_min": [38.2], "precipitation_probability_max": [80]}}))
os.utime(pathlib.Path(wall.CACHE, "weather.json"), (now.timestamp(), now.timestamp()))
assert wall.weather(now) == ("42°", "Rain, 48° / 38°, rain 80%"), wall.weather(now)

# calendar: needs the pinned libraries (local/venv); skipped under plain python3
if wall.icalendar is None:
    print("wall: calendar part skipped (no icalendar; run with local/venv/bin/python3)")
else:
    url = pathlib.Path(_t, "cal.url"); url.write_text("http://example.invalid/cal.ics\n")
    wall.CAL_URL = url
    pathlib.Path(wall.CACHE, "family.ics").write_text("\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:test",
        "BEGIN:VEVENT", "UID:1", "DTSTART:20261215T090000", "DTEND:20261215T100000", "SUMMARY:Past today", "END:VEVENT",
        "BEGIN:VEVENT", "UID:2", "DTSTART:20261215T170000", "DTEND:20261215T180000", "SUMMARY:Piano", "END:VEVENT",
        "BEGIN:VEVENT", "UID:3", "DTSTART;VALUE=DATE:20261216", "DTEND;VALUE=DATE:20261217", "SUMMARY:Field trip", "END:VEVENT",
        "BEGIN:VEVENT", "UID:4", "DTSTART:20261201T130000", "DTEND:20261201T140000", "RRULE:FREQ=WEEKLY;BYDAY=WE",
        "SUMMARY:Swim", "END:VEVENT",
        "BEGIN:VEVENT", "UID:5", "DTSTART:20261218T130000", "DTEND:20261218T140000", "SUMMARY:Too late", "END:VEVENT",
        "END:VCALENDAR", ""]))
    os.utime(pathlib.Path(wall.CACHE, "family.ics"), (now.timestamp(), now.timestamp()))
    assert wall.events(now) == [("Today 5:00 PM", "Piano"), ("Wed All day", "Field trip"), ("Wed 1:00 PM", "Swim")], wall.events(now)
print("wall: PASS")
