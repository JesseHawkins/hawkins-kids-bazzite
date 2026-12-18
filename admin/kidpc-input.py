#!/usr/bin/env python3
"""Drive a kid PC's real screen for tests: keyboard, mouse, unlock, screenshots (#134).

Usage (PC = leo, ruby or juno; the kid account has the same name):
  python3 admin/kidpc-input.py start PC          start the input daemon (root only, stops itself after 1 h)
  python3 admin/kidpc-input.py stop PC           stop it and remove its socket
  python3 admin/kidpc-input.py wake PC           small mouse move: the screen wakes up
  python3 admin/kidpc-input.py unlock PC         type the kid's password at the lock screen (local/secrets)
  python3 admin/kidpc-input.py type PC TEXT      type TEXT (US layout)
  python3 admin/kidpc-input.py key PC NAME...    press keys: enter, esc, meta, tab, backspace, or a raw code
  python3 admin/kidpc-input.py click PC X Y      left click at pixel X,Y (1920x1080)
  python3 admin/kidpc-input.py shot PC FILE      save a screenshot of the kid's screen to FILE (PNG)
  python3 admin/kidpc-input.py lock PC           lock the kid's session

How (docs/plan.md, Dec 17 and 18):
- ydotoold runs as a transient root unit with a 0600 socket, only while a test runs. Kids cannot reach it.
- `ydotool type` drops Shift on these PCs ('abcXYZ!7' arrived as 'abcxyz17'), so text becomes explicit key
  presses with Shift around the shifted characters.
- Key presses go to the PC on stdin (`sudo -n sh -s`): sudo logs only "sh -s", never the keys. The kid's
  password comes from local/secrets/kid-passwords.env (0600, gitignored) and is never printed.
- Mouse: KWin's pointer acceleration is turned off for the virtual device, then a move to the top left
  corner and a relative move land on the exact pixel.
- The lock screen's auth worker starts a few seconds after the screen wakes; unlock waits for it.
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETS = os.path.join(ROOT, "local", "secrets", "kid-passwords.env")
SOCK = "/run/hawkins-ydotool.sock"
PCS = ("leo", "ruby", "juno")

LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", [30, 48, 46, 32, 18, 33, 34, 35, 23, 36, 37, 38, 50, 49, 24, 25, 16,
                                                   19, 31, 20, 22, 47, 17, 45, 21, 44]))
DIGITS = dict(zip("1234567890", range(2, 12)))
SHIFT_DIGITS = dict(zip("!@#$%^&*()", range(2, 12)))
OTHER = {" ": (57, False), "-": (12, False), "_": (12, True), "=": (13, False), "+": (13, True), ".": (52, False),
         ">": (52, True), ",": (51, False), "<": (51, True), "/": (53, False), "?": (53, True), ";": (39, False),
         ":": (39, True), "'": (40, False), '"': (40, True), "[": (26, False), "{": (26, True), "]": (27, False),
         "}": (27, True), "\\": (43, False), "|": (43, True), "`": (41, False), "~": (41, True), "\n": (28, False)}
NAMED = {"enter": 28, "esc": 1, "meta": 125, "tab": 15, "backspace": 14, "space": 57, "up": 103, "down": 108,
         "left": 105, "right": 106, "ctrl": 29, "alt": 56, "shift": 42}


def keycode(c):
    """(code, shift) for one character, US layout."""
    if c in LETTERS:
        return LETTERS[c], False
    if c.lower() in LETTERS:
        return LETTERS[c.lower()], True
    if c in DIGITS:
        return DIGITS[c], False
    if c in SHIFT_DIGITS:
        return SHIFT_DIGITS[c], True
    if c in OTHER:
        return OTHER[c]
    raise ValueError("no key for %r" % c)


def text_script(text):
    """Shell lines of ydotool key presses that type text, Shift pressed explicitly."""
    lines = []
    for c in text:
        k, shift = keycode(c)
        lines.append("ydotool key %s%d:1 %d:0%s >/dev/null" % ("42:1 " if shift else "", k, k, " 42:0" if shift else ""))
    return "\n".join(lines) + "\n"


def press_script(names):
    out = []
    for n in names:
        k = NAMED.get(n.lower()) if not n.isdigit() else int(n)
        if k is None:
            raise ValueError("unknown key %r (use %s or a code)" % (n, ", ".join(NAMED)))
        out.append("ydotool key %d:1 %d:0 >/dev/null" % (k, k))
    return "\n".join(out) + "\n"


def ssh(pc, command, stdin=None, check=True):
    r = subprocess.run(["ssh"] + ([] if stdin is not None else ["-n"]) + ["jesse@kidpc-" + pc, command],
                       input=stdin, capture_output=True, text=stdin is None or isinstance(stdin, str))
    if check and r.returncode:
        err = r.stderr if isinstance(r.stderr, str) else r.stderr.decode(errors="replace")
        raise SystemExit("%s: %s" % (pc, err.strip()[-300:]))
    return r


def as_root(pc, script):
    """Run a script as root on the PC from stdin, with the ydotool socket set; nothing of it is logged."""
    return ssh(pc, "sudo -n sh -s", stdin="export YDOTOOL_SOCKET=%s\nset -e\n%s" % (SOCK, script))


def start(pc):
    ssh(pc, "systemctl is-active -q hawkins-ydotoold || sudo -n systemd-run -q --unit=hawkins-ydotoold --collect "
            "-p RuntimeMaxSec=3600 ydotoold --socket-path=%s --socket-perm=0600; "
            "for i in $(seq 1 20); do sudo -n test -S %s && exit 0; sleep 0.3; done; exit 1" % (SOCK, SOCK))
    # flat pointer acceleration on the virtual device, so mouse moves land on the exact pixel
    u = pc
    ssh(pc, "E=\"env DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u %s)/bus\"; "
            "for d in $(sudo -n runuser -u %s -- $E busctl --user tree org.kde.KWin --list 2>/dev/null | "
            "grep /org/kde/KWin/InputDevice/event); do "
            "sudo -n runuser -u %s -- $E busctl --user get-property org.kde.KWin $d org.kde.KWin.InputDevice name | "
            "grep -q ydotoold && sudo -n runuser -u %s -- $E busctl --user set-property org.kde.KWin $d "
            "org.kde.KWin.InputDevice pointerAccelerationProfileFlat b true; done; true" % (u, u, u, u), check=False)


def stop(pc):
    ssh(pc, "sudo -n systemctl stop hawkins-ydotoold 2>/dev/null; sudo -n rm -f %s; true" % SOCK)


def wake(pc):
    start(pc)
    as_root(pc, "ydotool mousemove -x 5 -y 0 >/dev/null\nydotool mousemove -x -5 -y 0 >/dev/null\n")


def locked(pc):
    r = ssh(pc, "s=$(loginctl list-sessions --no-legend | awk '$3==\"%s\" && $4==\"seat0\" {print $1}'); "
                "loginctl show-session $s -p LockedHint --value" % pc, check=False)
    return r.stdout.strip() == "yes"


def password(pc):
    with open(SECRETS) as f:
        for line in f:
            if line.startswith(pc + "="):
                return line.rstrip("\n").split("=", 1)[1]
    raise SystemExit("no password for %s in %s" % (pc, SECRETS))


def unlock(pc):
    if not locked(pc):
        print("%s: already unlocked" % pc)
        return 0
    wake(pc)
    time.sleep(4)                                   # the lock screen's auth worker starts after the wake
    as_root(pc, "for i in $(seq 1 30); do ydotool key 14:1 14:0 >/dev/null; done\n" + text_script(password(pc)) +
            "ydotool key 28:1 28:0 >/dev/null\n")
    time.sleep(4)
    ok = not locked(pc)
    print("%s: %s" % (pc, "unlocked" if ok else "STILL LOCKED"))
    return 0 if ok else 1


def click(pc, x, y):
    start(pc)
    as_root(pc, "ydotool mousemove -x -3000 -y -3000 >/dev/null\nydotool mousemove -x %d -y %d >/dev/null\n"
                "ydotool click 0xC0 >/dev/null\n" % (x, y))


def shot(pc, path):
    r = ssh(pc, "R=/run/user/$(id -u %s); W=$(sudo -n ls $R | grep -m1 -E '^wayland-[0-9]$'); T=$R/.qa-shot.png; "
                "sudo -n runuser -u %s -- env XDG_RUNTIME_DIR=$R WAYLAND_DISPLAY=$W DBUS_SESSION_BUS_ADDRESS=unix:path=$R/bus "
                "QT_QPA_PLATFORM=wayland timeout 20 spectacle --background --nonotify --fullscreen --pointer --output $T "
                ">/dev/null 2>&1; sudo -n cat $T; sudo -n rm -f $T" % (pc, pc), stdin=b"", check=False)
    if not r.stdout.startswith(b"\x89PNG"):
        raise SystemExit("%s: no screenshot" % pc)
    with open(path, "wb") as f:
        f.write(r.stdout)
    print(path)


def lock(pc):
    ssh(pc, "s=$(loginctl list-sessions --no-legend | awk '$3==\"%s\" && $4==\"seat0\" {print $1}'); "
            "sudo -n loginctl lock-session $s" % pc)


def main(argv):
    if len(argv) < 2 or argv[1] not in PCS:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, pc, rest = argv[0], argv[1], argv[2:]
    if cmd == "start":
        start(pc)
    elif cmd == "stop":
        stop(pc)
    elif cmd == "wake":
        wake(pc)
    elif cmd == "unlock":
        return unlock(pc)
    elif cmd == "type":
        start(pc)
        as_root(pc, text_script(" ".join(rest)))
    elif cmd == "key":
        start(pc)
        as_root(pc, press_script(rest))
    elif cmd == "click":
        click(pc, int(rest[0]), int(rest[1]))
    elif cmd == "shot":
        shot(pc, rest[0])
    elif cmd == "lock":
        lock(pc)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
