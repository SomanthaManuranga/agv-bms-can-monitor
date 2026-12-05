# AGV Monitor – live BMS dashboard (English / Deutsch)

Real-time web dashboard for the AGV battery (BMS), running on the Raspberry Pi of the AGV.
Open it from any phone, tablet or laptop in the same network: **http://team1.local:8080**
On a laptop without the AGV: double-click `run_local.bat` → **http://localhost:8080**

```
 BMS ──CAN 500k──► CAN HAT ──► can0 ──► [ Docker: agv-monitor ]  ──► browser (phone / laptop)
                                         ├─ source     socketcan | replay | simulate
                                         ├─ devices    BMS decoder (+ future devices)
                                         ├─ store      values, freshness, 60 min history, alarms, event log
                                         ├─ recorder   raw CAN log, 1 file / hour
                                         └─ API        REST + WebSocket + dashboard files
```

The dashboard is **read-only**: nothing is ever sent on the CAN bus.

## Features
- Live values over a WebSocket (2 updates/s): state of charge, voltage, current, power,
  charging / discharging state, time to empty / full, temperatures, FET and status flags
- 12 cell voltages with lowest / highest cell and cell mismatch
- Trend charts (5 / 15 / 60 min), **CSV download**, touch support – no internet needed (no CDN, no build step)
- **Two languages:** English and German (button top right; numbers use `43.81` / `43,81`)
- Alarms and warnings (low SOC, cell voltage, mismatch, temperature, BMS offline, CAN errors,
  values that stopped updating, recording problems) and an **event log** with time stamps
- Battery info (pack type, serial, software, charge cycles, operating hours), CAN diagnostics
- "All signals" table – shows every signal of every device automatically
- Long-term recording of the raw CAN data (replayable)
- Phone, tablet and desktop layout; dark and light theme

## Robustness (version 1.1)
| Risk | What the dashboard does |
|---|---|
| One CAN message stops, the others continue | Every value has its own time stamp. After 10 s it is shown as "–", a warning names it, and computed values (power, cell min/max) no longer use it |
| BMS silent | "BMS offline" after 3 s, page dims, values disappear after 10 s |
| `can0` goes down ("Network is down") | The backend reconnects every 2 s, the dashboard shows a CAN alarm |
| A bug or a broken frame in a decoder | Counted (`decode_errors`), everything else keeps running |
| The acquisition or publish task crashes | It is logged and restarted automatically |
| Value jitters around a limit | An alarm stays visible 5 s after it cleared (no flicker) |
| Pi clock is wrong (no internet on the AGV) | Online/stale checks use the monotonic clock; the browser corrects chart and log times to its own clock |
| SD card fills up | Recording pauses below 1000 MB free space and reports it; old files are deleted after 14 days |
| Recording folder not writable | A warning is shown, the dashboard keeps working, retry every minute |
| Many alarms at once | The bar shows the 4 most important ones, the rest is in the event log |
| Too many browsers / a slow browser | Limit of 30 connections; a slow client is dropped after 2 s and cannot block the others |
| Wrong settings (text instead of a number) | The default is used and a warning is logged |
| Text from the CAN bus shown in the page | Always inserted as plain text (no HTML injection); strict Content-Security-Policy |
| Container security | Runs as normal user, read-only file system, no Linux capabilities |

Known limits: no login (use it only in the AGV's own network, or put a reverse proxy with
authentication in front); the trend history is kept in memory and starts empty after a restart
(the raw recordings on disk are kept); the Docker setup is written but **not yet tested on the Pi**.

## Folder structure
```
agv-dashboard/
├─ backend/app/
│  ├─ main.py          FastAPI app: background tasks, REST, WebSocket, static files
│  ├─ __main__.py      `python -m app` (host / port from the settings)
│  ├─ config.py        settings from environment variables (validated)
│  ├─ sources.py       socketcan (live) / replay (log file) frame sources
│  ├─ simulator.py     synthetic battery (drives + charges) for UI tests
│  ├─ store.py         values, freshness, history, alarms, event log, statistics
│  ├─ recorder.py      raw CAN recording with rotation and disk guard
│  └─ devices/
│     ├─ base.py       Device base class  ← add new devices here
│     └─ bms.py        BMS protocol (checked against the real recordings)
├─ backend/tests/      18 tests: decoder (real frames), store rules, web API
├─ frontend/           index.html, styles.css, app.js, charts.js, i18n.js (EN + DE texts)
├─ sample-data/        5 min of real BMS data (30 Nov 2026) for demos
├─ Dockerfile, docker-compose.yml, run_local.bat
```

## BMS protocol – what the real battery sends
Checked against the recordings from 30 Nov 2026. **The PDF (V1.09) is wrong in some places:**

| ID | Content | Note |
|---|---|---|
| 0x171 | pack voltage **1 mV/digit**, current 0.03125 A/digit, FET bits | PDF says 0.0078125 V |
| 0x172 | status flags, SOC %, remaining **10 mAh/digit**, nominal **1 Ah/digit** | PDF says 1 mAh |
| 0x176 | U batt, U terminal (mV), pack/ambient temp (0.1 °C) | as PDF |
| 0x17C–0x17E | cell 1–12 voltages (mV) | as PDF |
| 0x17F | cells 13/14, BQ current (mA), **event counter** (bytes 6-7) | |
| 0x100 | info frames **from** the BMS, byte 0 = type: 0x02 clock, 0x09 PIC SW + charge cycles, 0x14 MSP SW, 0x15 serial, 0x16 pack type, 0x18 operating hours | |

0x064, 0x173 and 0x174 from the PDF are not sent by this battery.
The cell voltage limits (3.0 / 3.3 / 4.15 / 4.2 V) assume NMC cells – adjust in `devices/bms.py`.

## Run it on your laptop (no hardware needed)
Easiest: **double-click `run_local.bat`**, then open http://localhost:8080
(`run_local.bat simulate` for the simulated battery). The first start takes about 1 minute.

Or by hand in Windows PowerShell, inside `agv-dashboard\backend`:
```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
$env:AGV_SOURCE="replay"; $env:AGV_REPLAY_FILE="..\sample-data\bms_2026-11-30_sample.log"
$env:AGV_HOST="127.0.0.1"; .venv\Scripts\python -m app
```
Any recording made on the Pi works the same way: point `AGV_REPLAY_FILE` at its `raw_can.log`.

Tests: `.venv\Scripts\pip install -r requirements-dev.txt` then `.venv\Scripts\python -m pytest tests`

## Deploy on the AGV (Raspberry Pi)
Requirements: `can0` comes up at boot (already done with `can0.service`).

1. Install Docker once (on the Pi):
   ```bash
   sudo apt update && sudo apt install -y docker.io docker-compose
   sudo usermod -aG docker team1      # then log out and in again
   ```
2. Copy this folder to the Pi (from the laptop, inside `software`; skip the `.venv` folder):
   ```bash
   scp -r agv-dashboard team1@team1.local:~/
   ```
3. Start it (on the Pi). The `data` folder must be created by you, so the container may write to it:
   ```bash
   cd ~/agv-dashboard && mkdir -p data && docker compose up -d --build
   ```
4. Open **http://team1.local:8080**. Because of `restart: unless-stopped` it starts by itself
   every time the AGV/Pi boots.

Useful: `docker compose logs -f` (logs), `docker compose down` (stop),
`docker compose --profile demo up -d` (demo with recorded data on port 8081).

## Settings (environment variables)
| Variable | Default | Meaning |
|---|---|---|
| AGV_SOURCE | socketcan | `socketcan`, `replay` or `simulate` |
| AGV_CAN_CHANNEL | can0 | CAN interface |
| AGV_REPLAY_FILE / _SPEED / _LOOP | – / 1.0 / 1 | replay options |
| AGV_HOST / AGV_PORT | 0.0.0.0 / 8080 | web address and port |
| AGV_PUBLISH_HZ | 2 | dashboard updates per second |
| AGV_HISTORY_MINUTES | 60 | trend history kept in memory |
| AGV_OFFLINE_AFTER_S | 3 | device counts as offline after this silence |
| AGV_STALE_AFTER_S | 10 | a single value counts as outdated after this time |
| AGV_ALARM_HOLD_S | 5 | an alarm stays visible this long after it cleared |
| AGV_MAX_CLIENTS | 30 | maximum number of connected browsers |
| AGV_RECORD_DIR | "" | folder for raw CAN recordings (live mode only) |
| AGV_RECORD_KEEP_DAYS | 14 | delete older recordings |
| AGV_RECORD_MIN_FREE_MB | 1000 | pause recording below this free disk space |

## API
| Endpoint | Content |
|---|---|
| `GET /api/meta` | devices and signal descriptions (unit, limits, EN/DE names) |
| `GET /api/snapshot` | all current values, stale list, alarms, statistics |
| `GET /api/history?minutes=15` | trend history |
| `GET /api/export.csv?minutes=60` | trend history as CSV download |
| `GET /api/events` | event log (alarms raised / cleared) |
| `GET /api/health` | status for monitoring |
| `WS /ws` | live snapshot stream (2/s) |

Texts that must be translated (battery state, status flags, alarms) are sent as
language-neutral codes; `frontend/i18n.js` holds the English and German wording.

## Extending it (long-term AGV development)
- **New CAN device** (motor controller, charger, IMU …): new file in `backend/app/devices/`,
  derive from `Device`, list the signals (with `label` and `label_de`), write `decode()`,
  register in `devices/__init__.py`. API, history, alarms, stale detection and the
  "All signals" table pick it up automatically.
- **New chart**: add one line to `CHARTS` in `frontend/app.js`.
- **New language**: copy the `en` block in `frontend/i18n.js`, translate it, add it to `LANGS`.
- **Long-term storage**: the raw recordings can be imported into a database
  (InfluxDB/TimescaleDB + Grafana) or replayed with `AGV_SOURCE=replay`.
- **Other systems** (fleet manager, ROS 2, MQTT, Node-RED): use `/api/snapshot` or the WebSocket,
  or add a publisher next to `publish_loop()` in `main.py`.
