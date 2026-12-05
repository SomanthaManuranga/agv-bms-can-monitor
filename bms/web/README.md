# AGV BMS dashboard – web frontend for the existing backend

Live dashboard (English / Deutsch) for the BMS data that `bms_live.py` already decodes.
**The backend is not changed.** Everything new is inside this `web` folder.

```
BMS ─CAN─► bms_live.py --json ──(1 JSON line per second)──► web/server.py ──► browser
           existing backend,                                 small web server,     phone / laptop
           unchanged                                         Python standard       http://<pi>:8080
                                                             library only
```

`web/server.py` starts the backend exactly like you do by hand (`python3 bms_live.py --json`),
reads the line it prints every second (the team data contract) and passes it, unchanged, to
every browser. If the backend stops (for example CAN "Network is down"), the server starts it
again after 3 seconds and the dashboard shows why it stopped.

Why a small server is needed at all: a browser cannot read CAN or the output of a Python
program. Something has to hand the data to the browser over HTTP – that is all `server.py` does.
It needs no extra packages and never sends anything to the CAN bus.

## Files
| File | What it is |
|---|---|
| `server.py` | web server: starts `bms_live.py --json`, live stream, 1 h history, CSV export |
| `static/index.html`, `styles.css` | the page and its design (dark / light, phone / desktop) |
| `static/app.js` | dashboard logic: values, alarms, event log, charts |
| `static/signals.js` | **names (EN/DE), units and alarm limits** – edit limits here |
| `static/i18n.js` | all English and German texts |
| `static/charts.js` | trend chart (no internet / CDN needed) |
| `bms-web.service` | autostart without Docker (variant A) |
| `Dockerfile`, `docker-compose.yml` | autostart with Docker (variant B) |
| `sample/decoded_sample.jsonl`, `run_local.bat` | test on a laptop without the AGV |

## Test on the laptop (no AGV needed)
Double-click **`run_local.bat`** → http://localhost:8080 (replays 5 minutes of real data).
Or with any recording: `python web\server.py --replay path\to\decoded.jsonl`

## Deploy on the Raspberry Pi
The dashboard must run **on the Pi**, because the Pi has the CAN connection. Laptops and phones
only open the address in a browser.

### 1. Copy the `web` folder to the Pi
On the laptop (PowerShell), inside the folder that contains `web`:
```powershell
scp -r web team1@<pi-address>:~/bms/
```
`<pi-address>` is `team1.local` or the Pi's IP address (on the Pi: `hostname -I`).

### 2. First test by hand
On the Pi (`can0` must be up, the same as for `bash bms.sh live`):
```bash
cd ~/bms
venv/bin/python web/server.py
```
Open **http://<pi-address>:8080** on the laptop or phone (same Wi-Fi). Stop with Ctrl+C.
`bash bms.sh record` can run at the same time – both only listen on the bus.

### 3. Start automatically when the Pi boots – choose ONE variant
**Variant A – systemd (simplest):**
```bash
sudo cp ~/bms/web/bms-web.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now bms-web.service
```
**Variant B – Docker (as on the project slide: "web server running in Docker"):**
```bash
sudo apt update && sudo apt install -y docker.io docker-compose
sudo usermod -aG docker team1        # then log out and in again
cd ~/bms && docker compose -f web/docker-compose.yml up -d --build
```
Do not run A and B together (both use port 8080). The Docker variant is written but
**not yet tested on the Pi**.

## What the dashboard shows
State of charge, voltage, current, power, charging / discharging / idle, time to empty or full,
temperatures, FET and status flags, all cell voltages (lowest / highest / mismatch), trend
charts (5 / 15 / 60 min) with CSV download, battery information, alarms with an event log,
system status (backend running? last data? recording on?) and an "All signals" table that
lists every key of the data-contract line – keys you add to `to_contract()` later appear there
by themselves.

## Alarms
Limits are in `static/signals.js` (cell limits assume NMC cells: 3.0 / 3.3 / 4.15 / 4.2 V).
The page also reports: backend not running, no data for 5 s, BMS offline (`bms_online` false),
server not reachable. An alarm stays visible 5 s after it cleared, so it cannot flicker.
The event log lives in the browser: it starts when the page is opened.

## Web addresses
| Address | Content |
|---|---|
| `/` | the dashboard |
| `/api/stream` | live stream (Server-Sent Events), one message per backend line |
| `/api/latest` | the latest data-contract line + server status |
| `/api/history?minutes=60` | trend values of the last minutes |
| `/api/export.csv?minutes=60` | all values as CSV |
| `/api/health` | server status |

## Good to know
- The dashboard is read-only and has no login – use it in the AGV's own network only.
- The backend keeps the last value of a signal even if one CAN message stops; the page can only
  see the whole BMS going offline (`bms_online`). Fixing this would need a change in `bms_live.py`.
- Trend history is kept in memory (1 hour) and starts empty when the server restarts.
  Long-term data: `bash bms.sh record`.
- Options: `server.py --port 8080 --channel can0 --host 0.0.0.0`
