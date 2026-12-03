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


class FilterModule:
    def filters(self):
        return {"tk_parse": tk_parse, "tk_parse_conf": tk_parse_conf}
