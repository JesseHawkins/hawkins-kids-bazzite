"""Offline test of admin/kidpc-wall.py (#101). Run: python3 -I ansible/tests/test_wall.py"""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import tempfile

HERE = pathlib.Path(__file__).resolve().parents[2]
os.environ.setdefault("HAWKINS_CALENDARS", str(HERE / "ansible/calendars.example"))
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
print("wall: PASS")
