# Wall display (#101)

A Kindle Paperwhite 4 on the wall shows the day for all three kids: day kind, next break, FUN and PC TIME
left with bars, FUN hours, bank, and sales. It refreshes every 5 minutes.

## How it works

1. `admin/kidpc-wall.py` (homelab timer `kidpc-wall`, every 5 min) reads each kid's meters from the PC and the
   school calendars. It writes `local/wall/screen.png` (1072x1448, 8-bit gray) and `local/wall/api/display`.
2. `admin/wall/docker-compose.yml` (Caddy 2.11.9, pinned by digest, healthcheck) serves `local/wall/` on port 8091.
   Only the Kindle (10.42.67.41) and homelab itself may read it; others get 403.
3. The Kindle runs the TRMNL Kindle client. It asks `GET /api/display`, then shows `image_url`.

Why not the full TRMNL server (Terminus)? The Kindle client uses only `/api/display`. Terminus adds a database,
an account and a template language, and we would still render our own screen. Two static files do the same job.

Preview without the Kindle: `python3 admin/kidpc-wall.py --out /tmp/wall` and open `/tmp/wall/screen.png`.

## Setup (once)

Homelab (Claude):
```
bash admin/kidpc-schedule-timer.sh install
docker compose -f admin/wall/docker-compose.yml up -d
```

Homelab firewall (Jesse; it is outside this project). Opens port 8091 to the Kindle only:
```
sudo firewall-cmd --permanent --add-rich-rule='rule family="ipv4" source address="10.42.67.41" port port="8091" protocol="tcp" accept'
sudo firewall-cmd --reload
```

Kindle (Jesse, physical). Firmware 5.15.1 (388934 042) is below the WinterBreak limit. Done on this Kindle:
1. Jailbroken with WinterBreak (`jb.sh v2.6.0`), hotfix run (`libkh/bin/fbink` present).
2. Files copied from homelab, only into `extensions/` and `mrpackages/`:
   - `extensions/MRInstaller/` from `kual-mrinstaller-1.7.N-r19303.tar.xz`
     (sha256 `36b3c28a44ad1a91609cc82d2bb9836ad6d7125ba1f63596307bf93f17a9255e`).
   - `mrpackages/Update_KUALBooklet_c6ac782_install.bin` from `KUAL-c6ac782-20250419.tar.xz`
     (tar sha256 `8dace9db8ff7b7de80662a48e830296990e978efc71c281efde43b370bc7afe3`, bin sha256
     `1cc7bd5d8744e48c390b310717311d513a8c05547101791880af6fd4f241a765`).
   - `extensions/TRMNL_KINDLE/` from `mbirth/trmnl-kindle` commit `3466e1dd3f08c6c17e3f1c66fb5dbdd7faf5471d`
     (`zip_example/`), plus `TRMNL.conf` with `BASE_URL="http://10.42.67.245:8091"`, `API_KEY="wall"`.
   All files came from the MobileRead snapshots thread (https://www.mobileread.com/forums/showthread.php?t=225030).
3. On the Kindle: eject, type `;log mrpi` in the search bar, wait for the KUAL book, open KUAL, start TRMNL.
4. Keep the Kindle on its charger. Frontlight: `BRIGHTNESS=8` in `TRMNL.conf` (0 to 24; set Dec 16, 2026, old file kept
   as `TRMNL.conf.bak-20261216`).
   The stock client deep-sleeps between refreshes, and deep sleep turns the frontlight off (seen Dec 16: light on
   about 10 s per refresh, then off). Fix: `admin/wall/kindle/trmnl-stay-awake.patch` on `TRMNL.sh` (commit 3466e1d,
   sha256 `a9bd95e2...6d34a1a`; original kept as `TRMNL.sh.orig-3466e1d`) plus `STAY_AWAKE_ON_POWER=1` in `TRMNL.conf`.
   When the battery says Charging, Full or Not charging, the client stays awake and keeps Wi-Fi and the light on.
   On battery (Discharging) it deep-sleeps as before. Apply: `patch extensions/TRMNL_KINDLE/TRMNL.sh < admin/wall/kindle/trmnl-stay-awake.patch`.
   TRMNL stops the Kindle UI. To get the UI back, hold the power button until it restarts.

Surprises:
- The client's JAILBREAK.md links the HF build of MRPI (`fw.notmarek.com/khf`). That build is for firmware 5.16.3 and
  later, and the page says not to use it on other firmware. This Kindle runs 5.15.1, so use the stock MRPI above.
- The client's KUAL link (`kindlemodding.org/.../Update_KUALBooklet_ALLDEVICES_KS2_install.bin`) returns 404. Use the
  KUAL from the MobileRead snapshots thread.
- `KUAL-v2.7.37` does not list the Paperwhite 4 (device code `2F7`). MRPI skipped it (see
  `extensions/MRInstaller/log/mrinstaller.log`). Use `KUAL-c6ac782-20250419`, which lists `2F7`.
- The KUAL installer is named `Update_*.bin`. It goes in `mrpackages/`, which only MRPI reads. Never put an
  `update*.bin` in the Kindle root: the Kindle updater reads that.

Proven on Dec 15, 2026 (access log, UTC): the Kindle (10.42.67.41, user agent `trmnl-display/0.1.1`) did
`GET /api/display` then `GET /screen.png?v=...` at 06:20:36 and again at 06:24:13 with a newer picture.
The picture is upright with no rotation (`WALL_ROTATE` stays 0). The second fetch came 217 s after the first, not 288 s.
Still unproven: many days of unattended running (RTC wake and Wi-Fi reconnect).

More surprises:
- `/api/display` must be compact JSON. The client reads it with `sed` and needs `"image_url":"..."` with no space.
  With spaces the Kindle polled every 64 s and never fetched the image (fixed in #121).
- While TRMNL runs, the Kindle UI is stopped and USB shows no drive (`Media removed` in `dmesg`). That is normal. Hold the
  power button about 40 s to get the UI back.
- Browsing `http://10.42.67.245:8091/` from homelab gets 403: the source address is then 10.42.67.245, not 127.0.0.1.
  Test from homelab with `http://127.0.0.1:8091/screen.png`.
- Docker is not enabled at boot on homelab. After a reboot the wall stays stale until Docker starts.

If the picture shows sideways, set `Environment=WALL_ROTATE=90` in the timer's service (or 270) and re-render.

## Later (needs Jesse)

- Done Dec 15: weather and the family calendar (see below).

## Weather and family calendar (Jesse approved Dec 15)

- Weather: Open-Meteo, no account. Location in `local/wall-config.json` (`{"lat": .., "lon": ..}`, city level
  now; put the exact home location there if wanted). Cached 30 minutes in `local/cache/`.
- Calendar: the private iCal link lives only in `local/secrets/family-calendar.url` (mode 600). It holds a token:
  never put it in the repo, an issue or a log. Cached 15 minutes. The wall shows up to 4 events, the rest of today
  and tomorrow.
- Libraries for the calendar (repeating events): pinned in `admin/wall/requirements.txt`, in a venv:
  ```
  python3 -m venv --system-site-packages local/venv
  local/venv/bin/pip install -r admin/wall/requirements.txt
  ```
  Without the venv the wall still works, with no calendar. A failed fetch keeps the last good copy.
- Calendar test: `local/venv/bin/python3 -I ansible/tests/test_wall.py` (plain python3 skips that part).
- Too small across the room? A 7.5 inch TRMNL panel uses the same `/api/display` and the same picture logic.

## Bath day (Jesse, Dec 17, #142)

- On odd-numbered dates the header shows a bathtub icon and BATH DAY! between the day name and the temperature, all day.
- Icon: U+1F6C1 from the black and white Noto Emoji font (`google-noto-emoji-fonts`, on homelab). Without that font
  the words still show.
- The words shrink to fit between "Wednesday" and a 3-digit temperature.
