"""Offline test of ansible/files/hawkins-mytime.py (#95). Run: python3 -I ansible/tests/test_mytime.py"""
import importlib.machinery
import importlib.util
import os
import pathlib
import tempfile

HERE = pathlib.Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader("mt", str(HERE / "files/hawkins-mytime.py"))
spec = importlib.util.spec_from_loader("mt", loader)
mt = importlib.util.module_from_spec(spec)
loader.exec_module(mt)

P = {"day": "school", "reason": "school day", "free": False, "fun_left": 1500, "fun_base": 3600, "fun_max": 7200,
     "fun_window": "16:15-19:30", "pc_left": 9000, "pc_cap": 14400, "bank": 1800, "mode": "enforce", "asks_left": 2,
     "sales": [{"note": "Drawing apps", "rate": 0.5, "meter": "pc"}],
     "top": [["web:YouTube", 900], ["app:plasmashell", 400], ["minecraft", 1200], ["app:x", 30]]}
t = mt.text(P)
for want in ("School day", "FUN left: 0:25", "Today: 1:00, up to 2:00 with your bank", "FUN hours: 4:15 PM to 7:30 PM",
             "PC TIME left: 2:30 of 4:00", "Bank: 0:30", "Drawing apps (half PC TIME)", "0:20  Minecraft", "0:15  YouTube"):
    assert want in t, (want, t)
assert "plasmashell" not in t and "Counting only" not in t, t
t = mt.text(dict(P, mode="observe", day="offday", reason="sick day", free=False, fun_window=None))
assert "No school today (sick day)" in t and "No FUN hours today" in t and "Counting only" in t, t
assert "FUN: no limit today" in mt.text(dict(P, free=True, day="free"))
assert mt.text(dict(P, day="offday", reason="no school: snow day")).startswith("No school today (snow day)")
# Steam ids never show raw (#145)
mt.steam_name = lambda appid: {"42910": "Magicka"}.get(appid, "Steam game %s" % appid)
S = dict(P, top=[["steam:42910", 660], ["app:steam_app_42910", 420], ["app:steam_app_7", 300], ["steam:8", 120]],
         names={"steam:8": "Peak"})
t = mt.text(S)
assert "0:11  Magicka" in t and "0:05  Steam game 7" in t and "0:02  Peak" in t and "steam_app" not in t, t
assert t.count("Magicka") == 1, t
assert mt.clock("09:30") == "9:30 AM" and mt.clock("12:05") == "12:05 PM" and mt.clock("00:10") == "12:10 AM"

# ask: writes one file named user.<time> in the asks folder
with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "asks"))
    mt.VAR = d
    calls = []
    mt.kdialog = lambda *a: calls.append(a) or type("R", (), {"returncode": 0, "stdout": "  build my castle \n"})()
    mt.ask("leo")
    files = os.listdir(os.path.join(d, "asks"))
    assert len(files) == 1 and files[0].startswith("leo."), files
    assert open(os.path.join(d, "asks", files[0])).read() == "build my castle"
    assert calls[-1][0] == "--passivepopup"
print("mytime: PASS")
