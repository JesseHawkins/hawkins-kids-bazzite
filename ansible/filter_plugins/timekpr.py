"""Parse Timekpr-nExT user settings.

tk_parse:      `timekpra --userinfo` output ("KEY: value" lines).
tk_parse_conf: the saved user file /var/lib/timekpr/config/timekpr.<user>.conf
               ("KEY = value" lines; activities as PLAYTIME_ACTIVITY_NNN).
`timekpra --userinfo` in 0.5.11 prints the PLAYTIME_* booleans as False even
when they are True. Cause (read from the installed code, issue #2): the server
sends them over dbus as dbus.Boolean, and the client tests
str(value).lower() == "true" (client/admin/adminprocessor.py:407). The string
of dbus.Boolean(True) is "1", so the test fails. The saved file wins.
"""
import re

_INFO = re.compile(r"^([A-Z0-9_]+):\s?(.*)$")
_CONF = re.compile(r"^([A-Z0-9_]+)\s*=\s?(.*)$")
_ACT = re.compile(r"^PLAYTIME_ACTIVITY_(\d+)$")


def tk_parse(lines):
    out = {}
    for line in lines:
        m = _INFO.match(line)
        if m:
            out[m.group(1)] = m.group(2).rstrip()
    return out


def tk_parse_conf(text):
    out, acts = {}, []
    for line in text.splitlines():
        m = _CONF.match(line.strip())
        if not m:
            continue
        key, val = m.group(1), m.group(2).rstrip()
        a = _ACT.match(key)
        if a:
            acts.append((int(a.group(1)), val))
        else:
            out[key] = val
    if acts or "PLAYTIME_ENABLED" in out:
        out["PLAYTIME_ACTIVITIES"] = ";".join(v for _, v in sorted(acts))
    return out


def _hm(text):
    """'0730' -> (7, 30)."""
    text = str(text).strip()
    if not re.fullmatch(r"\d{4}", text) or int(text[:2]) > 24 or int(text[2:]) > 59:
        raise ValueError("bad time %r, want HHMM" % text)
    return int(text[:2]), int(text[2:])


def _window(text):
    a, b = str(text).split("-")
    return _hm(a), _hm(b)


def tk_hours(hours, game, rounding="inward"):
    """Build an ALLOWED_HOURS_n string.

    hours: PC usable window "HHMM-HHMM" (end must be on the hour).
    game:  game window "HHMM-HHMM". Timekpr can only mark whole hours as game hours
           (unaccounted hours are written "!H"; with PLAYTIME_UNACCOUNTED_INTERVALS_ENABLED
           False, game processes are killed there). The window is rounded to whole hours:
           inward (start up, end down: never allows games outside the window) or outward.
    """
    (sh, sm), (eh, em) = _window(hours)
    if em:
        raise ValueError("usable window must end on the hour: %s" % hours)
    gs, ge = tk_game_hours(game, rounding)
    out = []
    for h in range(sh, eh):
        name = "%d[%02d-59]" % (h, sm) if h == sh and sm else str(h)
        out.append(name if gs <= h < ge else "!" + name)
    return ";".join(out)


def tk_game_hours(game, rounding="inward"):
    (gh, gm), (ge_h, ge_m) = _window(game)
    if rounding == "inward":
        return gh + (1 if gm else 0), ge_h
    if rounding == "outward":
        return gh, ge_h + (1 if ge_m else 0)
    raise ValueError("rounding must be inward or outward")


def tk_game_seconds(game, rounding="inward"):
    """Game seconds per day: length of the rounded game window."""
    a, b = tk_game_hours(game, rounding)
    return max(0, b - a) * 3600


class FilterModule:
    def filters(self):
        return {
            "tk_parse": tk_parse,
            "tk_parse_conf": tk_parse_conf,
            "tk_hours": tk_hours,
            "tk_game_seconds": tk_game_seconds,
        }
