<div align="center">

# AGV Battery Monitor: Live BMS Data over CAN on a Raspberry Pi

**Reads the battery management system (BMS) of an automated guided vehicle over CAN bus, decodes it on a
Raspberry Pi 5 and shows it as a live web dashboard on any phone or laptop in the AGV's network.
Read-only by design: nothing is ever sent on the CAN bus.**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](#run-it-on-a-laptop-no-hardware-needed)
[![FastAPI](https://img.shields.io/badge/FastAPI-REST%20%2B%20WebSocket-009688?logo=fastapi&logoColor=white)](agv-dashboard)
[![CAN](https://img.shields.io/badge/CAN-500%20kbit%2Fs%20SocketCAN-E34F26)](bms/BMS_CAN_Signals.md)
[![Raspberry Pi](https://img.shields.io/badge/Raspberry%20Pi%205-CAN%20HAT-A22846?logo=raspberrypi&logoColor=white)](#hardware)
[![Docker](https://img.shields.io/badge/Docker-compose-2496ED?logo=docker&logoColor=white)](agv-dashboard/docker-compose.yml)
[![License: MIT](https://img.shields.io/badge/Code-MIT-green.svg)](LICENSE)

[📊 Dashboard](agv-dashboard) · [🔌 CAN signal reference](bms/BMS_CAN_Signals.md) · [🧰 Pi tools](bms) · [🖨️ 3D-printed lid](hardware/pi5-can-hat-lid)

*Methods of Digital Automation · M.Sc. Artificial Intelligence for Industrial Applications ·
OTH Amberg-Weiden · Winter Semester 2026/27 · Team AGV-AVBD1*

*Status: work in progress*

</div>

---

<p align="center"><img src="docs/banner.svg" width="100%" alt="Animated data path: BMS to CAN bus, Raspberry Pi, decoder, store and dashboard"></p>

<p align="center"><img src="docs/dashboard-live.gif" width="100%" alt="The live dashboard while the simulated battery is discharging: state of charge, current, power and cell voltages update"></p>
<p align="center"><em>The live dashboard (dark theme) with the built-in battery simulator.</em></p>

## TL;DR

| | |
|---|---|
| **Problem** | The AGV's battery only talks CAN. Its values could be seen with the vendor's Windows tool and a USB adapter, but not on the vehicle, not live for the team and not for other software. |
| **Approach** | Raspberry Pi 5 + CAN HAT listens on the bus (500 kbit/s) → Python decodes the BMS frames → a small web server streams the values to the browser over a WebSocket. |
| **Protocol work** | The signal table was checked frame by frame against real recordings and the vendor's viewer. **Two scale factors in the vendor document turned out to be wrong**, and an undocumented info frame (serial number, charge cycles, operating hours) was decoded. |
| **Dashboard** | State of charge, voltage, current, power, 12 cell voltages with mismatch, temperatures, FET and status flags, trend charts, CSV export, alarms and event log. English and German, phone and desktop, dark and light, no internet needed. |
| **Robustness** | Every value has its own time stamp and goes stale by itself; the backend reconnects when `can0` drops; a broken frame is counted and never stops the rest. |
| **Tests** | 18 backend tests (decoder on real frames, store rules, web API) and decoder self-tests; a 5-minute real recording is included for demos. |

## System

```mermaid
flowchart LR
    B["BMS<br/>12S1P · 120 Ah"] -- "CAN 2.0B · 500 kbit/s" --> H["CAN HAT<br/>(MCP2515)"]
    H --> C["can0<br/>SocketCAN"]
    subgraph PI["Raspberry Pi 5"]
        C --> S["source<br/>socketcan · replay · simulate"]
        S --> D["devices<br/>BMS decoder"]
        D --> ST["store<br/>values · freshness · history<br/>alarms · event log"]
        S --> R["recorder<br/>raw CAN log, 1 file / hour"]
        ST --> A["API<br/>REST + WebSocket"]
    end
    A --> W["Browser<br/>phone · tablet · laptop"]
```

## What is in this repository

| Folder | What it is |
|---|---|
| [`agv-dashboard/`](agv-dashboard) | **Main application.** FastAPI backend (CAN source, decoder, store with alarms and history, raw recorder) and a dependency-free frontend. Runs in Docker on the Pi or locally with recorded data. |
| [`bms/`](bms) | **Tools for the Pi.** `bms.dbc` signal database, `bms_live.py` (live table or one JSON line per second with `cantools`), `bms.sh` helper (set up CAN, record, status) and the [CAN signal reference](bms/BMS_CAN_Signals.md). |
| [`bms/web/`](bms/web) | A second, minimal dashboard that needs only the Python standard library: it wraps `bms_live.py --json` and serves it to the browser. Systemd unit and Docker setup included. |
| [`tools/`](tools) | First hand-written decoder (`struct`, no DBC) and a BMS simulator that sends the battery's frames for bench tests. |
| [`hardware/pi5-can-hat-lid/`](hardware/pi5-can-hat-lid) | Parametric, 3D-printable lid for the official Raspberry Pi 5 case with a CAN HAT on top (generator script, STL files, fit test rings). |

## Reverse-checking the BMS protocol

The vendor document describes the CAN messages, but the real battery does not fully agree with it. Every signal
was checked against bus recordings and against the values shown in the vendor's viewer.

| ID | Content | Finding |
|---|---|---|
| `0x171` | pack voltage, current, FET bits | voltage is **1 mV per digit**, not 0.0078125 V as documented |
| `0x172` | status flags, SOC, remaining and nominal capacity | **10 mAh** and **1 Ah** per digit, not 1 mAh as documented |
| `0x176` | battery and terminal voltage, pack and ambient temperature | as documented |
| `0x17C`–`0x17E` | cell voltages 1–12 (1 mV) | as documented |
| `0x17F` | cells 13/14, gauge current, **event counter** | the counter in bytes 6–7 is not documented |
| `0x100` | info frames: clock, software versions, serial number, pack type, charge cycles, operating hours | documented as a command *to* the BMS; the firmware broadcasts it. Decoded here, **never sent**. |

One hardware lesson: with only the BMS and the Pi on the bus, the Pi must run in normal mode (not listen-only)
with the 120 Ω termination on. Otherwise no node acknowledges the frames and the BMS repeats one frame without
end. The software still never transmits a data frame.

## Dashboard

<p align="center"><img src="docs/dashboard.png" width="100%" alt="Dashboard in the light theme, replaying a real BMS recording"></p>
<p align="center"><em>Light theme, replaying the included recording of the real battery.</em></p>

## Robustness

| Risk | What the dashboard does |
|---|---|
| One CAN message stops, the others continue | Each value has its own time stamp; after 10 s it is shown as "–", a warning names it, and computed values stop using it |
| BMS silent | "BMS offline" after 3 s, the page dims |
| `can0` goes down | The backend reconnects every 2 s and shows a CAN alarm |
| A broken frame or a decoder bug | Counted as a decode error; everything else keeps running |
| Pi clock is wrong (no internet on the AGV) | Online and stale checks use the monotonic clock; the browser corrects displayed times |
| SD card fills up | Recording pauses below 1000 MB free space; old files are deleted after 14 days |
| A slow or extra browser | Limit of 30 connections; a slow client is dropped and cannot block the others |
| Text from the CAN bus shown in the page | Always inserted as plain text, with a strict Content-Security-Policy |

The full list is in the [dashboard README](agv-dashboard/README.md).

## Run it on a laptop (no hardware needed)

Windows: double-click `agv-dashboard\run_local.bat`, then open <http://localhost:8080>. It replays the included
real recording; `run_local.bat simulate` uses a simulated battery that drives and charges.

By hand, inside `agv-dashboard/backend`:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt            # Windows: .venv\Scripts\pip
export AGV_SOURCE=replay AGV_REPLAY_FILE=../sample-data/bms_2026-11-30_sample.log AGV_HOST=127.0.0.1
.venv/bin/python -m app
```

Tests:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests
```

## Deploy on the AGV

On the Raspberry Pi, with `can0` up at 500 kbit/s:

```bash
cd agv-dashboard && mkdir -p data && docker compose up -d --build
```

The container runs as a normal user with a read-only file system and restarts with the Pi. Settings (source,
ports, limits, recording) are environment variables; see the [dashboard README](agv-dashboard/README.md).
Note that the Docker setup is written but has not yet been tested on the Pi; the systemd variant in
[`bms/web`](bms/web) is the alternative.

## API

| Endpoint | Content |
|---|---|
| `GET /api/meta` | devices and signal descriptions (unit, limits, English and German names) |
| `GET /api/snapshot` | all current values, stale list, alarms, statistics |
| `GET /api/history?minutes=15` | trend history |
| `GET /api/export.csv?minutes=60` | trend history as CSV |
| `GET /api/events` | event log |
| `GET /api/health` | status for monitoring |
| `WS /ws` | live snapshot stream, 2 per second |

New CAN devices (motor controller, charger, …) are added as one file in `agv-dashboard/backend/app/devices/`;
API, history, alarms and the "All signals" table pick them up automatically.

## Hardware

- Raspberry Pi 5 in the official case, Waveshare RS485 CAN HAT (MCP2515)
- AGV lithium battery, 12S1P, 120 Ah, with CAN BMS
- [Custom 3D-printed lid](hardware/pi5-can-hat-lid) that fits over the case with the HAT mounted

<p align="center"><img src="hardware/pi5-can-hat-lid/preview.png" width="60%" alt="3D-printable lid for the Raspberry Pi 5 case with CAN HAT"></p>

## Known limits

- No login: use the dashboard only inside the AGV's own network, or behind a reverse proxy with authentication.
- Trend history is kept in memory and starts empty after a restart (raw recordings on disk are kept).
- Messages `0x064`, `0x173` and `0x174` from the vendor document were not seen in the Pi recordings.
- Charge/discharge inhibit and fault bits are not yet located in the protocol.

## Team and license

Team project of Team AGV-AVBD1 in the course *Methods of Digital Automation*. Code: [MIT](LICENSE).
The vendor's protocol document, drivers and viewer software are not part of this repository.
