#!/usr/bin/env python3
"""
bms_live.py - read the AGV BMS over CAN and print decoded values (Daten 1 + Daten 2).
MDA Topic 1 · Team AGV-AVBD1

The Pi only RECEIVES. It never sends data frames to the BMS.

Usage on the Raspberry Pi (can0 must already be up, normal mode, 500 kbit/s):
    python3 bms_live.py              # live table, refreshes every second
    python3 bms_live.py --json       # one JSON line per second (data contract)
    python3 bms_live.py --channel vcan0   # replay / simulator
"""
import argparse, json, time, os
from datetime import datetime, timezone
import can, cantools

HERE = os.path.dirname(os.path.abspath(__file__))
db = cantools.database.load_file(os.path.join(HERE, "bms.dbc"))
KNOWN_IDS = {m.frame_id for m in db.messages}
INFO_ID = 0x100                         # multiplexed info frame (byte 0 = command)
ASCII_CMDS = {0x15: "serial_number", 0x16: "pack_type"}
RAW_CMDS = {0x17: "info17_hex", 0x1B: "info1b_hex", 0x25: "info25_hex"}   # meaning not yet known

SYS_FLAGS = {0x1: "CHARGING", 0x2: "DISCHARGING", 0x4: "IDLE_CHARGE", 0x8: "POWER_OFF",
             0x10: "GO_TO_SLEEP", 0x20: "WORKSHOP_MODE", 0x40: "COLLISION",
             0x80: "IDLE_DISCHARGE", 0x100: "POWER_ON", 0x200: "RECUPERATE"}


def status_text(v):
    return [name for bit, name in SYS_FLAGS.items() if v & bit] or ["UNKNOWN"]


def handle_frame(msg, signals, extra):
    """Decode one CAN frame into `signals` (numeric) and `extra` (text / raw)."""
    fid, data = msg.arbitration_id, bytes(msg.data)
    if fid == INFO_ID and data:
        cmd = data[0]
        if cmd in ASCII_CMDS:
            extra[ASCII_CMDS[cmd]] = data[1:].split(b"\x00")[0].decode("ascii", "replace").strip()
            return True
        if cmd in RAW_CMDS:
            extra[RAW_CMDS[cmd]] = data[1:].hex(" ").upper()
    signals.update(db.decode_message(fid, data))
    return True


def r(v, n):
    """Round for display/JSON; keeps None."""
    return None if v is None else round(v, n)


def to_contract(s, x, last_rx):
    """Map decoded CAN signals -> team data contract (docs/data_contract.md)."""
    cells = [round(s[f"Cell_{i}"], 3) for i in range(1, 15) if s.get(f"Cell_{i}", 0) > 0]
    volt = s.get("Ubatt", s.get("PackVoltage"))
    curr = s.get("Current", s.get("FastCurrent"))
    sysst = int(s["SystemStatus"]) if "SystemStatus" in s else None
    clock = None
    if "Clock_Year" in s:
        clock = (f"{int(s['Clock_Year']):04d}-{int(s['Clock_Month']):02d}-{int(s['Clock_Day']):02d} "
                 f"{int(s['Clock_Hour']):02d}:{int(s['Clock_Minute']):02d}:{int(s['Clock_Second']):02d}")
    sw = (f"{int(s['MSP_SW_Major']):02d}.{int(s['MSP_SW_Minor']):02d}"
          if "MSP_SW_Major" in s else None)
    rem = s.get("RemainingCapacity")
    return {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        # --- Daten 1: live values ---
        "pack_voltage_v": r(volt, 3),
        "pack_voltage_bq_v": r(s.get("PackVoltage"), 3),
        "ubatt_msp_v": r(s.get("Ubatt"), 3),
        "terminal_voltage_v": r(s.get("Uklemme"), 3),
        "current_a": r(curr, 3),
        "current_bq_a": r(s.get("BQ_Current"), 3),
        "power_w": round(volt * curr, 1) if None not in (volt, curr) else None,
        "soc_pct": s.get("RelSOC", s.get("RelSOC_Fast")),
        "temp_c": [r(s[k], 1) for k in ("TempPack", "TempAmbient") if k in s],
        "cell_v": cells,
        "cell_mismatch_mv": round((max(cells) - min(cells)) * 1000) if cells else None,
        "remaining_capacity_ah": r(rem, 2),
        "nominal_capacity_ah": s.get("NominalCapacity"),
        "fet_charge_on": bool(s.get("FET_ChargePort", 0)),
        "fet_discharge_on": bool(s.get("FET_DischargePort", 0)),
        "precharge_ok": bool(s.get("PrechargeSuccessful", 0)),
        "status": status_text(sysst) if sysst is not None else [],
        "status_raw": sysst,
        "charger_connected": bool(s.get("ChargerConnected", 0)),
        # --- Daten 2: statistics & info ---
        "charge_cycles": r(s.get("ChargeCycles"), 1),
        "hours_idle": r(s.get("Hours_Idle"), 1),
        "hours_discharge": r(s.get("Hours_Discharge"), 1),
        "hours_charge": r(s.get("Hours_Charge"), 1),
        "event_count": s.get("EventCount"),
        "sw_version": sw,
        "num_cells": s.get("NumCellsSeries"),
        "serial_number": x.get("serial_number"),
        "pack_type": x.get("pack_type"),
        "bms_clock": clock,
        "info17_hex": x.get("info17_hex"),     # candidate: inhibit / fault bits
        "info1b_hex": x.get("info1b_hex"),
        "bms_online": (time.time() - last_rx) < 2.0,
    }


# ---------- display: same layout as BatteryDataViewer (Daten 1 / Daten 2) ----------
ON, OFF, NA = "\u25cf", "\u25cb", "-"      # ● on   ○ off   - not transmitted


def led(flag):
    return NA if flag is None else (ON if flag else OFF)


def f(v, n=None, scale=1):
    if v is None:
        return "n/a"
    v = v * scale
    return f"{v:.{n}f}" if n is not None else str(v)


def row(l_lab, l_val, l_unit, r_lab="", r_val="", r_unit=""):
    left = f"  {l_lab:<22}{l_val:>8} {l_unit:<4}"
    right = f"{r_lab:<31}{r_val:>8} {r_unit}" if r_lab else ""
    return f"{left}  {right}"


def show(c):
    st = c["status_raw"]
    bit = (lambda m: None if st is None else bool(st & m))
    b1 = c["info1b_hex"].split()[-1] if c["info1b_hex"] else None   # BQ LEDs (unverified)
    bq_chg = None if b1 is None else bool(int(b1, 16) & 1)
    bq_dsg = None if b1 is None else bool(int(b1, 16) & 2)
    os.system("clear")
    print(f"AGV BMS monitor  \u00b7  {c['ts']}")
    print("\n                 Charge   Discharge   Battery connected   Precharge OK")
    print(f"  MSP              {led(c['fet_charge_on'])}         {led(c['fet_discharge_on'])}"
          f"           {led(c['bms_online'])}                 {led(c['precharge_ok'])}")
    print(f"  BQ *             {led(bq_chg)}         {led(bq_dsg)}")

    print("\n  \u2550\u2550 Data 1 " + "\u2550" * 70)
    print(row("Upack (BQ)", f(c["pack_voltage_bq_v"], 2), "[V]",
              "Nominal capacity", f(c["nominal_capacity_ah"], 0), "[Ah]"))
    print(row("Current (MSP)", f(c["current_a"], 0, 1000), "[mA]",
              "Actual capacity at full charge", NA, "[Ah]"))
    print(row("Current (BQ)", f(c["current_bq_a"], 0, 1000), "[mA]",
              "Remaining capacity", f(c["remaining_capacity_ah"], 0, 1000), "[mAh]"))
    t = c["temp_c"] + [None, None]
    print(row("Temp battery", f(t[0], 1), "[C]",
              "Remaining rel. capacity", f(c["soc_pct"], 0), "[%]"))
    print(row("Temp ambient (MSP)", f(t[1], 1), "[C]",
              "Cell mismatch", f(c["cell_mismatch_mv"], 0), "[mV]"))
    print()
    print(row("Serial number", c["serial_number"] or "n/a", "",
              "Manufacturer designation", c["pack_type"] or "n/a", ""))
    print(row("Hardware version", NA, "",
              "Software version", c["sw_version"] or "n/a", ""))
    print()
    cells = c["cell_v"]
    half = (len(cells) + 1) // 2 + 1 if len(cells) == 12 else (len(cells) + 1) // 2   # 7 | 5 like viewer
    for i in range(half):
        left = f"  Cell voltage {i+1:<2}  {cells[i]:>7.3f} [V]"
        j = i + half
        right = f"Cell voltage {j+1:<2}  {cells[j]:>7.3f} [V]" if j < len(cells) else ""
        print(f"{left}        {right}")

    print("\n  \u2550\u2550 Data 2 " + "\u2550" * 70)
    print(row("Ubatt (MSP value)", f(c["ubatt_msp_v"], 2), "[V]",
              "Number of charge cycles", f(c["charge_cycles"], 1), ""))
    print(row("Uterminal (MSP value)", f(c["terminal_voltage_v"], 2), "[V]",
              "Operating hours idle", f(c["hours_idle"], 1), "[h]"))
    print(row("Total number of events", f(c["event_count"]), "",
              "Operating hours discharge", f(c["hours_discharge"], 1), "[h]"))
    print(row("", "", "", "Operating hours charge", f(c["hours_charge"], 1), "[h]"))
    print("\n  System status")
    print(f"    CHG {led(bit(0x1))}   DSG {led(bit(0x2))}   IDLE {led(None if st is None else bool(st & 0x84))}"
          f"   PreChg {NA}   PwrOn {led(bit(0x100))}   Workshop {led(bit(0x20))}")
    print(f"  Charge inhibit    CHG_OT {NA}  CHG_UT {NA}  CHG_OV {NA}  PWR_OFF {NA}  CEL_MM {NA}")
    print(f"  Discharge inhibit DSG_OT {NA}  DSG_UT {NA}  DSG_UV {NA}  DSG_CUT {NA}  DSG_OC {NA}")
    print(f"                    PRE_CHG {NA}  PWR_OFF {NA}  CEL_MM {NA}")
    print(f"  BQ fault bits     OCD {NA}  SCD {NA}  OV {NA}  UV {NA}")
    print(f"\n  {ON} on   {OFF} off   {NA} not transmitted / not yet decoded")
    print("  * BQ LEDs taken from 0x100 CMD 0x1B (unverified)")
    print(f"  raw 0x17: {c['info17_hex']}   raw 0x1B: {c['info1b_hex']}   BMS clock: {c['bms_clock']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", default="can0")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    bus = can.Bus(interface="socketcan", channel=a.channel)   # receive only
    signals, extra, last_rx, next_out = {}, {}, 0.0, time.time() + 1
    try:
        while True:
            msg = bus.recv(timeout=0.2)
            if msg and msg.arbitration_id in KNOWN_IDS and not msg.is_error_frame:
                try:
                    handle_frame(msg, signals, extra)
                    last_rx = time.time()
                except Exception:
                    pass
            if time.time() >= next_out:
                c = to_contract(signals, extra, last_rx)
                print(json.dumps(c), flush=True) if a.json else show(c)
                next_out += 1
    except KeyboardInterrupt:
        pass
    finally:
        bus.shutdown()


if __name__ == "__main__":
    main()
