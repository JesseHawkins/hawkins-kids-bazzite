#!/usr/bin/python3
# Remove terminal pins (taskbar + start menu Favorites) for non-admin users.
# Run as the user, before plasmashell and kactivitymanagerd start.
# Admins (wheel) are left alone. Idempotent; logs to the journal (tag hawkins-unpin).
import grp, os, re, shutil, sqlite3, syslog, tempfile

APPS = ("org.kde.konsole.desktop", "org.gnome.Ptyxis.desktop")
syslog.openlog("hawkins-unpin")
log = lambda m: syslog.syslog(syslog.LOG_INFO, m)

def is_admin():
    try:
        return grp.getgrnam("wheel").gr_gid in os.getgroups()
    except KeyError:
        return False

def is_terminal(item):
    item = item.strip()
    return any(item == a or item == "applications:" + a for a in APPS)

def clean_list_file(path, key):
    # rewrite "key=a,b,c" lines without terminal entries
    if not os.path.isfile(path):
        return 0
    with open(path) as f:
        lines = f.readlines()
    removed = 0
    for i, line in enumerate(lines):
        m = re.match(r"^(%s=)(.*?)(\r?\n)?$" % re.escape(key), line)
        if not m:
            continue
        items = m.group(2).split(",")
        keep = [x for x in items if not is_terminal(x)]
        if len(keep) != len(items):
            removed += len(items) - len(keep)
            lines[i] = m.group(1) + ",".join(keep) + (m.group(3) or "")
    if removed:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
        with os.fdopen(fd, "w") as f:
            f.writelines(lines)
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    return removed

def clean_db(path):
    if not os.path.isfile(path):
        return 0
    targets = ["applications:" + a for a in APPS]
    q = ",".join("?" * len(targets))
    db = sqlite3.connect(path, timeout=10)
    removed = 0
    with db:
        for (t,) in db.execute("select name from sqlite_master where type='table'").fetchall():
            cols = [r[1] for r in db.execute(f'pragma table_info("{t}")')]
            if "targettedResource" in cols:
                removed += db.execute(
                    f'delete from "{t}" where targettedResource in ({q})', targets).rowcount
    db.close()
    return removed

def main():
    if is_admin():
        return
    home = os.path.expanduser("~")
    cfg = os.environ.get("XDG_CONFIG_HOME", os.path.join(home, ".config"))
    data = os.environ.get("XDG_DATA_HOME", os.path.join(home, ".local/share"))
    n_task = clean_list_file(os.path.join(cfg, "plasma-org.kde.plasma.desktop-appletsrc"), "launchers")
    n_order = clean_list_file(os.path.join(cfg, "kactivitymanagerd-statsrc"), "ordering")
    n_db = clean_db(os.path.join(data, "kactivitymanagerd/resources/database"))
    log(f"user={os.environ.get('USER', '?')} taskbar={n_task} ordering={n_order} db_rows={n_db}")

try:
    main()
except Exception as e:  # never block login
    log(f"error: {e!r}")
