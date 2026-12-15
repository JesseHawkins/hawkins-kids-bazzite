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

Kindle (Jesse, physical, about 30 minutes). Firmware 5.15.1 is below the WinterBreak limit.
1. Jailbreak with WinterBreak, then install KUAL and MRPI (steps in the client's JAILBREAK.md).
2. Install the client: `mbirth/trmnl-kindle` (MIT), tested on a Paperwhite 10th gen with firmware 5.15.1.1.
   Copy `zip_example/` to `extensions/TRMNL_KINDLE/` on the Kindle.
3. In `TRMNL.conf`: `BASE_URL="http://10.42.67.245:8091"`, `API_KEY="wall"` (the server ignores it).
4. Start it from KUAL. Keep the Kindle on its charger.

If the picture shows sideways, set `Environment=WALL_ROTATE=90` in the timer's service (or 270) and re-render.

## Later (needs Jesse)

- Weather: needs the home location sent to a weather service (Open-Meteo, no account). Approve first.
- Family calendar: needs the iCal link.
- Too small across the room? A 7.5 inch TRMNL panel uses the same `/api/display` and the same picture logic.
