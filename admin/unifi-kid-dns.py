#!/usr/bin/env python3
"""Kid PCs may use AdGuard DNS only (#90): USG-Pro-4 legacy firewall rules, set through the UniFi API.

The gateway is a USG-Pro-4: UniFi traffic rules (v2 API) do not apply to it; LAN_IN rules do.
Rule 2010 drops DNS (53, 853, TCP and UDP) from the kid PCs to any routed address. AdGuard
(.250, .251) is on the same subnet, so lookups to it never pass the gateway. Rule 2011 drops all
traffic from the kid PCs to well-known public DNS-over-HTTPS resolver addresses.
Key: UNIFI_KEY in /srv/homelab/config/secrets/unifi.env (never printed).

Usage: python3 admin/unifi-kid-dns.py show | apply | remove
"""
import json, ssl, sys, urllib.request
key = [l.split("=",1)[1].strip() for l in open("/srv/homelab/config/secrets/unifi.env") if l.startswith("UNIFI_KEY=")][0]
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
V1 = "https://10.42.67.242:11443/proxy/network/api/s/default/"
def api(method, path, body=None):
    req = urllib.request.Request(V1 + path, method=method, data=None if body is None else json.dumps(body).encode(), headers={"X-API-KEY": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=15) as r: return json.loads(r.read() or b"null")["data"]
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read()[:500].decode(errors="replace")); sys.exit(1)
P = "hawkins "
GROUPS = {
    P + "kid PCs": ("address-group", ["10.42.67.20", "10.42.67.21", "10.42.67.22"]),
    P + "DNS ports": ("port-group", ["53", "853"]),
    P + "public DNS resolvers": ("address-group", ["1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4", "9.9.9.9", "149.112.112.112",
        "208.67.222.222", "208.67.220.220", "94.140.14.14", "94.140.15.15", "185.228.168.9", "185.228.169.9",
        "76.76.2.0", "76.76.10.0", "45.90.28.0", "45.90.30.0"]),
}
cmd = sys.argv[1]
groups = {g["name"]: g for g in api("GET", "rest/firewallgroup")}
rules = [r for r in api("GET", "rest/firewallrule") if r.get("name", "").startswith(P)]
if cmd == "show":
    for g in groups.values():
        if g["name"].startswith(P): print("group", g["name"], g["group_members"])
    for r in rules: print("rule", r["rule_index"], r["name"], r["action"], r["protocol"], r["enabled"])
elif cmd == "apply":
    ids = {}
    for name, (gtype, members) in GROUPS.items():
        if name in groups:
            g = groups[name]; g["group_members"] = members; api("PUT", "rest/firewallgroup/" + g["_id"], g); ids[name] = g["_id"]
        else:
            ids[name] = api("POST", "rest/firewallgroup", {"name": name, "group_type": gtype, "group_members": members})[0]["_id"]
    template = [r for r in api("GET", "rest/firewallrule") if r.get("ruleset") == "LAN_IN"][-1]
    base = {k: v for k, v in template.items() if k not in ("_id", "site_id", "name", "rule_index", "action", "src_firewallgroup_ids", "dst_firewallgroup_ids", "protocol", "src_networkconf_id", "dst_networkconf_id")}
    base.update({"ruleset": "LAN_IN", "enabled": True, "logging": False, "state_established": False, "state_related": False,
                 "state_new": False, "state_invalid": False, "src_networkconf_id": "", "dst_networkconf_id": "",
                 "src_address": "", "dst_address": "", "src_mac_address": "", "dst_port": "", "src_port": ""})
    want = [
        dict(base, name=P + "kid PCs: no DNS except AdGuard (#90)", rule_index=2010, action="drop", protocol="tcp_udp",
             src_firewallgroup_ids=[ids[P + "kid PCs"]], dst_firewallgroup_ids=[ids[P + "DNS ports"]]),
        dict(base, name=P + "kid PCs: no public DNS-over-HTTPS (#90)", rule_index=2011, action="drop", protocol="all",
             src_firewallgroup_ids=[ids[P + "kid PCs"]], dst_firewallgroup_ids=[ids[P + "public DNS resolvers"]]),
    ]
    have = {r["name"]: r for r in rules}
    for w in want:
        if w["name"] in have:
            r = dict(have[w["name"]], **{k: v for k, v in w.items()}); api("PUT", "rest/firewallrule/" + r["_id"], r); print("updated", w["name"])
        else:
            api("POST", "rest/firewallrule", w); print("created", w["name"])
elif cmd == "remove":
    for r in rules: api("DELETE", "rest/firewallrule/" + r["_id"]); print("deleted rule", r["name"])
    for g in groups.values():
        if g["name"].startswith(P): api("DELETE", "rest/firewallgroup/" + g["_id"]); print("deleted group", g["name"])
