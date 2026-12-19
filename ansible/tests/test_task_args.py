"""Every shell/command task must survive Ansible's argument splitter (Dec 18: an apostrophe in a shell
comment, "KDE's", failed the task at run time on the PCs; tests/run.sh skips those per-user tasks).
Run: python3 -I ansible/tests/test_task_args.py"""
import pathlib

import yaml
from ansible.parsing.splitter import split_args

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULES = {"shell", "command", "ansible.builtin.shell", "ansible.builtin.command"}


def tasks(node):
    if isinstance(node, list):
        for x in node:
            yield from tasks(x)
    elif isinstance(node, dict):
        yield node
        for key in ("tasks", "pre_tasks", "post_tasks", "handlers", "block", "rescue", "always"):
            if key in node:
                yield from tasks(node[key])


bad, n = [], 0
for f in sorted(ROOT.glob("*.yml")) + sorted(ROOT.glob("tasks/*.yml")):
    for t in tasks(yaml.safe_load(f.read_text()) or []):
        for mod in MODULES & set(t):
            if isinstance(t[mod], str):
                n += 1
                try:
                    split_args(t[mod])
                except Exception as err:  # noqa: BLE001
                    bad.append("%s: %s: %s" % (f.name, t.get("name"), str(err).splitlines()[0]))
assert not bad, "\n".join(bad)
print("task args: PASS (%d shell/command tasks)" % n)
