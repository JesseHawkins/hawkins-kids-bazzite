#!/usr/bin/env python3
"""Generate the kid start menu from catalog/software.yml.

Writes under files/system/ (copied into the image):
  etc/xdg/menus/plasma-applications.menu      kid menu (no System Administration), replaces the stock KDE tree
  etc/xdg/menus/hawkins-admin-applications.menu  admin menu (with System Administration) for jesse
  usr/share/desktop-directories/hawkins-*.directory   folder names, icons, text
  usr/share/applications/hawkins-*.desktop            one kid-named launcher per app

Kid folders hold launchers. "System Administration" holds everything else, and
a catch-all "More" folder inside it collects any entry not placed anywhere, so
new software never appears in front of the kids by accident.

Usage:  python3 catalog/gen_menu.py            write files
        python3 catalog/gen_menu.py --check    exit 1 if files differ (no write)
"""
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "files" / "system"
MAX_DESC = 42  # longest text that fits one line under a name in the start menu


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def desktop_entry(fields):
    return "[Desktop Entry]\n" + "".join(f"{k}={v}\n" for k, v in fields.items())


def launcher(item):
    """Return (filename, text) for an item, or None if it is not installable."""
    src = item["source"]
    t = src["type"]
    if len(item["description"]) > MAX_DESC:
        raise SystemExit(f"description too long ({len(item['description'])} > {MAX_DESC}): {item['name']}")
    if t == "flatpak":
        exec_, icon = f"flatpak run {src['id']}", src["id"]
    elif t == "desktop":
        exec_, icon = f"gtk-launch {src['id']}", item.get("launcher_icon", "application-x-executable")
    elif t == "command":
        exec_, icon = src["exec"], item.get("launcher_icon", "application-x-executable")
    elif t == "web":
        exec_, icon = f"xdg-open {src['url']}", "internet-web-browser"
    else:
        return None  # rpm (unverified) and unresolved are not in the menu yet
    fields = {
        "Type": "Application",
        "Name": item["name"],
        "GenericName": item["app"],
        "Comment": item["description"],
        "Exec": exec_,
        "Icon": icon,
        "Terminal": "false",
        "StartupNotify": "true",
        "Categories": "X-Hawkins-Kids;",
        "Keywords": f"{item['app']};{item['difficulty']};",
        "X-Hawkins-Difficulty": item["difficulty"],
    }
    return f"hawkins-{slug(item['name'])}.desktop", desktop_entry(fields)


def directory(name, comment, icon):
    return desktop_entry({"Type": "Directory", "Name": name, "Comment": comment, "Icon": icon})


def build(doc):
    files = {}  # path relative to OUT -> text
    hidden = []  # original desktop ids replaced by launchers

    def add_dir(key, name, comment, icon):
        files[f"usr/share/desktop-directories/hawkins-{key}.directory"] = directory(name, comment, icon)
        return f"hawkins-{key}.directory"

    menus = []
    top_layout = []
    used = set()
    placed = {}  # source id -> item name; an app lives in exactly one place
    for cat in doc["categories"]:
        ck = slug(cat["name"])
        cdir = add_dir(ck, cat["name"], cat.get("description", ""), cat["theme_icon"])
        subs = []
        sub_layout = []
        for sub in cat["subfolders"]:
            sk = f"{ck}-{slug(sub['name'])}"
            sdir = add_dir(sk, sub["name"], sub.get("description", ""), sub["theme_icon"])
            fns = []
            for item in sub["items"]:
                made = launcher(item)
                if not made:
                    continue
                fn, text = made
                if fn in used:
                    raise SystemExit(f"duplicate launcher name: {fn}")
                used.add(fn)
                key = item["source"].get("id") or item["source"].get("url") or item["source"].get("exec")
                if key in placed:
                    raise SystemExit(f"{key} is in two places: {placed[key]} and {item['name']}")
                placed[key] = item["name"]
                files[f"usr/share/applications/{fn}"] = text
                fns.append(fn)
                src = item["source"]
                if src["type"] in ("flatpak", "desktop"):
                    hidden.append(src["id"] + ".desktop")
            if not fns:
                continue
            inc = "".join(f"        <Filename>{escape(f)}</Filename>\n" for f in fns)
            lay = "".join(f"      <Filename>{escape(f)}</Filename>\n" for f in fns)
            subs.append(
                f"    <Menu>\n      <Name>{sk}</Name>\n      <Directory>{sdir}</Directory>\n"
                f"      <Include>\n{inc}      </Include>\n      <Layout>\n{lay}      </Layout>\n    </Menu>\n"
            )
            sub_layout.append(f"      <Menuname>{sk}</Menuname>\n")
        if not subs:
            continue
        menus.append(
            f"  <Menu>\n    <Name>{ck}</Name>\n    <Directory>{cdir}</Directory>\n"
            + "".join(subs)
            + f"    <Layout>\n{''.join(sub_layout)}    </Layout>\n  </Menu>\n"
        )
        top_layout.append(f"    <Menuname>{ck}</Menuname>\n")

    kid_menus, kid_layout = list(menus), list(top_layout)

    # System Administration
    sa = doc["system_administration"]
    adir = add_dir("system-administration", sa["name"], sa["description"], sa["theme_icon"])
    asubs, alay = [], []
    for sub in sa["subfolders"]:
        sk = f"sysadmin-{slug(sub['name'])}"
        sdir = add_dir(sk, sub["name"], sub["description"], sub["theme_icon"])
        inc = "".join(f"        <Filename>{escape(i)}.desktop</Filename>\n" for i in sub["ids"])
        asubs.append(
            f"    <Menu>\n      <Name>{sk}</Name>\n      <Directory>{sdir}</Directory>\n"
            f"      <Include>\n{inc}      </Include>\n    </Menu>\n"
        )
        alay.append(f"      <Menuname>{sk}</Menuname>\n")
    ca = sa["catch_all"]
    cdir = add_dir("sysadmin-more", ca["name"], ca["description"], ca["theme_icon"])
    exc = "".join(f"        <Filename>{escape(h)}</Filename>\n" for h in sorted(set(hidden)))
    asubs.append(
        f"    <Menu>\n      <Name>sysadmin-more</Name>\n      <Directory>{cdir}</Directory>\n"
        f"      <OnlyUnallocated/>\n      <Include>\n        <All/>\n      </Include>\n"
        f"      <Exclude>\n{exc}      </Exclude>\n    </Menu>\n"
    )
    alay.append("      <Menuname>sysadmin-more</Menuname>\n")
    menus.append(
        f"  <Menu>\n    <Name>system-administration</Name>\n    <Directory>{adir}</Directory>\n"
        + "".join(asubs)
        + f"    <Layout>\n{''.join(alay)}    </Layout>\n  </Menu>\n"
    )
    top_layout.append("    <Menuname>system-administration</Menuname>\n")

    def menu_xml(layout, body, note):
        return (
            '<!DOCTYPE Menu PUBLIC "-//freedesktop//DTD Menu 1.0//EN"\n'
            '  "http://www.freedesktop.org/standards/menu-spec/1.0/menu.dtd">\n'
            f"<!-- Generated by catalog/gen_menu.py from catalog/software.yml. Do not edit by hand. {note} -->\n"
            "<Menu>\n  <Name>Applications</Name>\n  <Directory>kde-main.directory</Directory>\n"
            "  <DefaultAppDirs/>\n  <DefaultDirectoryDirs/>\n"
            f"  <Layout>\n{''.join(layout)}  </Layout>\n" + "".join(body) + "</Menu>\n"
        )

    # Kids and guest (XDG_MENU_PREFIX=plasma-): no System Administration folder.
    files["etc/xdg/menus/plasma-applications.menu"] = menu_xml(kid_layout, kid_menus, "Kid menu.")
    # Admin (jesse, XDG_MENU_PREFIX=hawkins-admin-, set by ansible/menu-admin.yml): everything.
    files["etc/xdg/menus/hawkins-admin-applications.menu"] = menu_xml(top_layout, menus, "Admin menu.")
    return files


def main():
    doc = yaml.safe_load((ROOT / "catalog" / "software.yml").read_text())
    files = build(doc)
    check = "--check" in sys.argv
    bad = 0
    # stale generated files
    existing = {
        str(p.relative_to(OUT))
        for pat in ("usr/share/applications/hawkins-*.desktop", "usr/share/desktop-directories/hawkins-*.directory")
        for p in OUT.glob(pat)
    }
    for stale in sorted(existing - set(files)):
        if check:
            print("stale:", stale)
            bad += 1
        else:
            (OUT / stale).unlink()
    for rel, text in files.items():
        p = OUT / rel
        if check:
            if not p.exists() or p.read_text() != text:
                print("differs:", rel)
                bad += 1
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
    print(f"{len(files)} files, {bad} problems" if check else f"wrote {len(files)} files")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
