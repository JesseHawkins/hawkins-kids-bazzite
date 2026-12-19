#!/usr/bin/env bash
# Wake the kid PCs with Wake-on-LAN (needs the wol command on homelab).
# Usage: bash admin/kidpc-wake.sh
## LAN
# juno
wol 18:60:24:f0:f9:90
# leo
wol 18:60:24:e6:01:34
# ruby
wol 18:60:24:e2:28:76

## WLAN
# juno
# leo
# ruby
