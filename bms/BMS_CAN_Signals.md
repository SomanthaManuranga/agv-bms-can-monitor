# AGV BMS – CAN Signal Reference (from "BMS CAN Parameter V1.09")

**Bus:** 500 kbit/s · CAN 2.0B · 11-bit standard IDs · **little endian** (low byte first)
**Timing:** ID 0x064 every 50 ms; IDs 0x171–0x17F follow 10 ms after each 0x064 (observed: ~100 ms cycle).
**Rule:** we only **listen**. ID **0x100 (hex)** is a *command message to the BMS* (time, version requests…) – never send it.

| ID dec | ID hex | Name | Content | Scale |
|---|---|---|---|---|
| 100 | 0x064 | Fast | Fast current (int16) · max discharge current · rel. SOC · system bits (precharge OK, discharge FET, recuperation allowed) | 10 mA · 1 A · 1 % |
| 369 | 0x171 | Pack | Pack voltage (uint16) · current (int16) · FET/charger/motor bits | **1 mV** (doc: 0.0078125 V ✗) · 0.03125 A |
| 370 | 0x172 | Status | SystemStatus bitfield · rel. SOC · remaining capacity · nominal capacity | 1 % · **10 mAh** · **1 Ah** (doc: 1 mAh ✗) |
| 371 | 0x173 | Cells coarse 1–8 | 8 × uint8 | 0.03125 V |
| 372 | 0x174 | Cells coarse 9–14 | 6 × uint8 | 0.03125 V |
| 374 | 0x176 | Volt/Temp | Ubatt · Uklemme (uint16) · TempPack · TempAmbient (int16) | 1 mV · 0.1 °C |
| 380 | 0x17C | Cells 1–4 | 4 × uint16 | 1 mV |
| 381 | 0x17D | Cells 5–8 | 4 × uint16 | 1 mV |
| 382 | 0x17E | Cells 9–12 | 4 × uint16 | 1 mV |
| 383 | 0x17F | Cells 13–14 + BQ current + **event counter** | 2 × uint16 · int16 · uint16 (bytes 6–7, not in doc) | 1 mV · 1 mA · 1 |
| 256 | **0x100** | **Info (multiplexed, byte 0 = CMD)**, sent by the BMS itself | see table below | |

### 0x100 info frame (verified against BatteryDataViewer "Daten 2", 30.11.2026)
| CMD | Content | Example → value |
|---|---|---|
| 0x02 | BMS clock: s, min, h, –, day, month, year−2000 | `02 00 0C 03 14 14 0B 2F` → 2047-11-20 03:12:00 (clock not set) |
| 0x09 | PIC SW version (b1.b2) · **charge cycles** (b3–4, 0.1) | `09 03 04 22 02 …` → 54.6 cycles ✔ |
| 0x14 | MSP SW version (b1.b2) · number of cells (b3) | `14 02 08 0C …` → 02.08, 12 cells ✔ |
| 0x15 | Serial number (ASCII) | `15 30 30 30 …` → "0000000" ✔ |
| 0x16 | Pack type (ASCII) | `16 31 32 53 31 50` → "12S1P" ✔ |
| 0x17 | unknown, all 0 → candidate for inhibit/fault bits (all off in viewer) | – |
| 0x18 | **Operating hours**: discharge (b1–2) · charge (b3–4) · idle (b5–6), 0.1 h | `18 7C 01 16 00 20 79` → 38.0 h · 2.2 h · 3100.8 h ✔ |
| 0x1B | unknown, last byte 0x03 | – |
| 0x25 | unknown | – |
Doc V1.09 lists only CMD 0x02/0x09/0x0A/0x14 and describes 0x100 as a command frame; the real firmware broadcasts it. **We never send on 0x100.**

Current sign: **discharge = negative**.
SystemStatus bits: 0x1 charging · 0x2 discharging · 0x4 idle charge · 0x8 power off · 0x10 go to sleep · 0x20 workshop · 0x40 collision · 0x80 idle discharge · 0x100 power on · 0x200 recuperate.

## Verification (24.11.2026)
PCAN-View capture decoded with `bms.dbc` = BatteryDataViewer values exactly:
Upack 43.72 V · TempBatt 21.0 °C · TempAmb 21.3 °C · cells 3.639–3.645 V · cell mismatch 6 mV · BQ current 0 mA.
Pack is **12S1P, 120 Ah** (cells 13/14 = 0).

## Verified on the real bus (Pi 5 + HAT, 24.11.2026)
- `171#43ABFFFF13000000` → 43.843 V · −0.031 A · FETs on, precharge OK → **pack voltage is 1 mV/digit**, not 0.0078125 V
- `172#04013B00DB1B7800` → status IDLE_CHARGE + POWER_ON · SOC 59 % · remaining 71.31 Ah · nominal 120 Ah → **10 mAh / 1 Ah per digit**
- Point-to-point BMS ↔ Pi must run in **normal mode** (not listen-only) and with the HAT 120R jumper **ON**; otherwise no ACK → the BMS retransmits one frame endlessly.

## Open points
- 0x064, 0x173, 0x174 never appear in the Pi recordings (0x174 was seen with PCAN) → possibly dropped by the MCP2515 (2 RX buffers, SPI at 2 MHz). Check `ip -s -d link show can0` for overruns.
- Charge/Discharge-Inhibit and BQ fault bits (OCD, SCD, OV, UV …) not yet located → probably CMD 0x17 or 0x1B; verify when a fault/inhibit is active.
