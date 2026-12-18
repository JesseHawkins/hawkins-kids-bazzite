"""Offline test of admin/kidpc-weekly.py (#100). Run: python3 -I ansible/tests/test_weekly.py"""
import datetime as dt
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
tmp = pathlib.Path(tempfile.mkdtemp())
os.environ.update(KIDPC_WEEKLY_DAYS=str(tmp / "days"), KIDPC_PROPOSALS=str(tmp / "proposals.json"),
                  KIDPC_CREDITS_DATA=str(tmp / "parents.json"), KIDPC_REPORTS=str(tmp / "reports"),
                  KIDPC_WEEKLY_WEB=str(tmp / "web"))
loader = importlib.machinery.SourceFileLoader("wk", str(ROOT / "admin/kidpc-weekly.py"))
spec = importlib.util.spec_from_loader("wk", loader)
wk = importlib.util.module_from_spec(spec)
loader.exec_module(wk)

assert wk.token("com.sweethome3d.Sweethome3d") == "sweethome3d" and wk.token("io.github.revisto.drum-machine") == "drummachine"
assert wk.used_by({"app:com-eteks-sweethome3d-SweetHome3D": 244, "web:YouTube": 900}, "sweethome3d") == 244

def day(date, kid, **kw):
    p = {"fun_spent": 3600, "pc_spent": 7200, "fun_left": 0, "pc_left": 3600, "free": False, "reason": "school day",
         "items": {"web:YouTube": 2000, "steam:42910": 1600, "app:org.kde.krita": 1200}}
    p.update(kw)
    f = tmp / "days" / kid / (date + ".json")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(p))

day("2026-12-15", "leo", reason="sick day", fun_left=300)
day("2026-12-16", "leo", items={"web:YouTube": 2000, "steam:42910": 1600, "app:org.kde.krita": 1200,
                                "app:steam_app_42910": 1500})   # Magicka's own window: not a second top item
day("2026-12-16", "ruby", items={"app:org.stellarium.Stellarium": 600, "app:plasmashell": 900, "app:x": 30})
day("2026-12-17", "juno", items={"app:x": 30})
for date, sites in (("2026-12-15", {"youtube.com": 1500, "scratch.mit.edu": 600, "en.wikipedia.org": 59}),
                    ("2026-12-16", {"youtube.com": 900}), ("2026-12-21", {"coolmathgames.com": 9000})):
    f = tmp / "web" / "leo" / (date + ".json")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(sites))
(tmp / "web" / "ruby").mkdir()
(tmp / "web" / "ruby" / "2026-12-16.json").write_text("{}")
(tmp / "days" / "steam-names.json").write_text(json.dumps({"42910": "Magicka"}))
(tmp / "parents.json").write_text(json.dumps({"awards": [{"user": "leo", "seconds": 900, "at": "2026-12-16T10:00"}]}))
text, props = wk.build(dt.date(2026, 12, 20))
assert "# Weekly report, Mon Dec 14 to Sun Dec 20" in text, text
assert "2 days with data. FUN 2:00 (1:00 a day), PC 4:00 (2:00 a day)." in text, text
assert "FUN ran out on 1 day, PC TIME on 0. Sick: Tue. Awards: 1 (0:15)." in text, text
assert "Top: YouTube 1:06, Magicka 0:53, Art Studio 0:40\n" in text, text
# Websites (#94): summed over the week, under a minute left out, a day after the week not counted.
assert "Websites (Firefox in front, 2 days): youtube.com 0:40, scratch.mit.edu 0:10\n" in text, text
assert "Websites (Firefox in front, 1 day): nothing over a minute" in text, text       # ruby: data, no browsing
assert text.count("Websites (") == 2, text                                      # juno: no data, no line
compile(wk.REMOTE, "REMOTE", "exec")
assert wk.game_windows({"minecraft": 1, "app:org.prismlauncher.PrismLauncher": 1, "app:steam_app_7": 1}) == {
    "app:org.prismlauncher.PrismLauncher"}, "steam window without its game is kept"
assert wk.nice("minecraft", {}) == "Minecraft"
assert wk.nice("app:steam_app_42910", {"42910": "Magicka"}) == "Magicka"            # #145: never a raw id
assert wk.nice("app:steam_app_7", {}) == "Steam game 7" and wk.nice("steam:7", {}) == "Steam game 7"
assert "Top: Explore the Night Sky 0:10\n" in text and "1 day with data." in text, text
assert "## Juno\n1 day with data." in text and "Top: nothing over a minute" in text, text
line = [l for l in text.splitlines() if l.startswith("Not opened this week: ")][0]
assert "Art Studio" not in line and line.endswith(", ...).") and line.count(",") == 10, line
assert len(props) == 3 and all(p["argv"][0] == "sale" and p["argv"][-1].startswith("Half PC TIME: ") for p in props), props
cats = [p["argv"][-1] for p in props]
assert "Half PC TIME: Art" not in cats and "Half PC TIME: Explore & Discover" not in cats, cats   # used ones rank last
assert props[0]["argv"][props[0]["argv"].index("--from") + 1] == "2026-12-21", props[0]
assert "nobody ran out of PC TIME" in text
assert wk.report(dt.date(2026, 12, 20), False) == 0
assert not (tmp / "proposals.json").exists(), "a preview must not replace the sent proposals"
wk.send = lambda text, proposals, end: 200
assert wk.report(dt.date(2026, 12, 20), True) == 0
saved = json.loads((tmp / "proposals.json").read_text())
assert saved["week_end"] == "2026-12-20" and len(saved["items"]) == 3 and saved["applied"] == []
assert oct((tmp / "reports" / "weekly-2026-12-20.md").stat().st_mode & 0o777) == "0o600"
print("weekly: PASS")
