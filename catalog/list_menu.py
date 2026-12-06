#!/usr/bin/env python3
"""List the kid start menu from catalog/software.yml and flag duplicates. Read only.

  python3 catalog/list_menu.py

Prints "Folder > Subfolder > Menu name | app" in menu order, then any repeated menu name, app name or
Flathub id. To change the menu: edit catalog/software.yml, run catalog/gen_menu.py, commit both.
"""
import collections
import pathlib

import yaml

d = yaml.safe_load((pathlib.Path(__file__).resolve().parent / "software.yml").read_text())
rows = []
for c in d["categories"]:
    for sf in c.get("subfolders", []):
        for i in sf.get("items", []):
            src = i.get("source", {})
            rows.append((c["name"], sf["name"], i["name"], i.get("app", ""), src.get("id", "")))
for r in rows:
    print("%s > %s > %s  |  %s" % (r[0], r[1], r[2], r[3]))
print("\n%d items" % len(rows))
bad = 0
for label, idx in (("menu name", 2), ("app", 3), ("Flathub id", 4)):
    dup = sorted(n for n, v in collections.Counter(r[idx].lower() for r in rows if r[idx]).items() if v > 1)
    if dup:
        bad += 1
        print("DUPLICATE %s: %s" % (label, ", ".join(dup)))
print("No duplicates." if not bad else "")
