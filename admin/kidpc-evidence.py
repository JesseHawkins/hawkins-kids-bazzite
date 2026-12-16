#!/usr/bin/env python3
"""Copy the rule-broken screenshots (#113) from the PCs to homelab, to look at them.

The PCs keep them 7 days in /var/lib/hawkins-evidence (root only). This copies them to
local/evidence/<pc>/<date>/ (gitignored, mode 0700/0600). Nothing is deleted on the PC.

Usage: kidpc-evidence.py [leo|ruby|juno|all]     then open local/evidence/
"""
import os
import pathlib
import subprocess
import sys
import tarfile
import io

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "local/evidence"
PCS = {"leo": "kidpc-leo", "ruby": "kidpc-ruby", "juno": "kidpc-juno"}


def fetch(kid):
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "jesse@" + PCS[kid],
                        "sudo -n sh -c 'test -d /var/lib/hawkins-evidence && tar -C /var/lib/hawkins-evidence "
                        "--exclude=state.json -cf - . || true'"], capture_output=True, timeout=120)
    if r.returncode != 0:
        print("%s: not reachable" % PCS[kid])
        return
    n = 0
    dest = OUT / kid
    if r.stdout:
        with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
            for m in tar.getmembers():
                if not m.isfile() or not m.name.endswith((".png", ".txt")) or ".." in m.name:
                    continue
                path = dest / m.name.lstrip("./")
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                path.write_bytes(tar.extractfile(m).read())
                os.chmod(path, 0o600)
                n += m.name.endswith(".png")
    os.chmod(OUT, 0o700) if OUT.exists() else None
    print("%s: %d screenshot%s in %s" % (PCS[kid], n, "" if n == 1 else "s", dest))
    for txt in sorted(dest.glob("*/*.txt")) if dest.exists() else []:
        print("   " + txt.read_text().strip())


def main(argv):
    which = (argv or ["all"])[0]
    if which != "all" and which not in PCS:
        print(__doc__)
        return 2
    OUT.mkdir(mode=0o700, parents=True, exist_ok=True)
    for kid in (PCS if which == "all" else [which]):
        fetch(kid)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
