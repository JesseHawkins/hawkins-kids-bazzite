"""Parse `timekpra --userinfo` output ("KEY: value" lines) into a dict."""
import re

_LINE = re.compile(r"^([A-Z0-9_]+):\s?(.*)$")


def tk_parse(lines):
    out = {}
    for line in lines:
        m = _LINE.match(line)
        if m:
            out[m.group(1)] = m.group(2).rstrip()
    return out


class FilterModule:
    def filters(self):
        return {"tk_parse": tk_parse}
