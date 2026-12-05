"""
BMS CAN decoder for the AGV battery.
Based on the document "BMS CAN Parameter V1.09".

Bus facts (from the document):
  - 500 kbit/s, CAN 2.0B, standard 11-bit IDs
  - Little endian: low byte first

Run on the Raspberry Pi:
    python3 bms_decoder.py          # live table, refreshed every second
    python3 bms_decoder.py --raw    # print every received frame instead

This program only LISTENS. It never sends anything to the BMS.
The decode() function can also be imported by the web backend later.
"""
import argparse
import struct
import time

NUM_CELLS = 12  # the AGV battery is "12S1P" = 12 cells in series

# ---- Message IDs sent by the BMS (document uses decimal, the bus shows hex) ----
ID_FAST = 0x064       # 100 dec: fast current, SOC, status (every 50 ms)
ID_PACK = 0x171       # 369 dec: pack voltage, current, FET status
ID_STATUS = 0x172     # 370 dec: system status, SOC, capacities
ID_CELLS_1 = 0x173    # 371 dec: coarse cell voltages 1-8
ID_CELLS_2 = 0x174    # 372 dec: coarse cell voltages 9-14
ID_VOLT_TEMP = 0x176  # 374 dec: voltages in mV, temperatures
ID_CELLS_MV = (0x17C, 0x17D, 0x17E, 0x17F)  # 380-383 dec: exact cell voltages
ID_COMMAND = 0x100    # command channel of the BMS - we NEVER send on it

# Capacity values in 0x172. The document says 1 digit = 1 mAh, but a 16-bit
# number can only hold up to 65535 mAh, and the battery is 120 Ah.
# -> Check this in the lab against BatteryDataViewer and fix the factor here.
CAPACITY_MAH_PER_DIGIT = 1

SYSTEM_STATUS_FLAGS = {
    0x001: "charging",
    0x002: "discharging",
    0x004: "idle (charge)",
    0x008: "power off",
    0x010: "going to sleep",
    0x020: "workshop mode",
    0x040: "collision",
    0x080: "idle (discharge)",
    0x100: "power on",
    0x200: "recuperating",
}


def _u16(data, i):
    """Unsigned 16-bit number, low byte first."""
    return struct.unpack_from("<H", data, i)[0]


def _s16(data, i):
    """Signed 16-bit number, low byte first."""
    return struct.unpack_from("<h", data, i)[0]


def decode(can_id, data):
    """Turn one CAN frame into a dict of named values. Unknown IDs give {}."""
    data = bytes(data)
    n = len(data)

    if can_id == ID_FAST and n >= 5:
        status = data[4]
        return {
            "fast_current_A": _s16(data, 0) * 0.01,  # discharge = negative
            "max_discharge_current_A": data[2],
            "soc_percent": data[3],
            "precharge_ok": bool(status & 0x01),
            "discharge_fet_on": bool(status & 0x02),
            "recuperation_allowed": bool(status & 0x04),
        }

    if can_id == ID_PACK and n >= 5:
        fet = data[4]
        return {
            "pack_voltage_V": _u16(data, 0) * 0.0078125,
            "pack_current_A": _s16(data, 2) * 0.03125,  # discharge = negative
            "charge_fet_on": bool(fet & 0x01),
            "discharge_fet_port_on": bool(fet & 0x02),
            "motor_connected": bool(fet & 0x04),
            "charger_connected": bool(fet & 0x08),
            "precharge_successful": bool(fet & 0x10),
        }

    if can_id == ID_STATUS and n >= 8:
        status = _u16(data, 0)
        return {
            "system_status_raw": status,
            "system_status": [name for bit, name in SYSTEM_STATUS_FLAGS.items() if status & bit],
            "soc_percent": data[2],
            "remaining_capacity_mAh": _u16(data, 4) * CAPACITY_MAH_PER_DIGIT,
            "nominal_capacity_mAh": _u16(data, 6) * CAPACITY_MAH_PER_DIGIT,
        }

    if can_id in (ID_CELLS_1, ID_CELLS_2):
        first = 1 if can_id == ID_CELLS_1 else 9
        return {f"cell_{first + i}_coarse_V": data[i] * 0.03125
                for i in range(n) if first + i <= NUM_CELLS}

    if can_id == ID_VOLT_TEMP and n >= 8:
        return {
            "u_batt_V": _u16(data, 0) / 1000,
            "u_terminal_V": _u16(data, 2) / 1000,
            "temp_pack_C": _s16(data, 4) * 0.1,
            "temp_ambient_C": _s16(data, 6) * 0.1,
        }

    if can_id in ID_CELLS_MV:
        first = 1 + 4 * ID_CELLS_MV.index(can_id)  # 1, 5, 9, 13
        values = {}
        for i in range(4):
            cell = first + i
            if can_id == 0x17F and i >= 2:
                break  # bytes 4-5 of 0x17F are the BQ current, not a cell
            if cell <= NUM_CELLS and n >= 2 * i + 2:
                values[f"cell_{cell}_V"] = _u16(data, 2 * i) / 1000
        if can_id == 0x17F and n >= 6:
            values["bq_current_mA"] = _s16(data, 4)
        return values

    if can_id == ID_COMMAND and n >= 1:
        # Info answers that may appear on 0x100 (we only read them).
        if data[0] == 0x09 and n >= 4:
            return {"sw_version_pic": f"{data[1]}.{data[2]:02d}", "cells_in_series": data[3]}
        if data[0] == 0x0A and n >= 8:
            return {"charge_cycles": _u16(data, 4) / 10,
                    "abs_soc_mAh": _u16(data, 6) * CAPACITY_MAH_PER_DIGIT}
        if data[0] == 0x14 and n >= 3:
            return {"sw_version_msp": f"{data[1]}.{data[2]:02d}"}

    return {}


def cell_summary(state):
    """Min, max and mismatch (max - min) of the exact cell voltages."""
    cells = [state[f"cell_{c}_V"] for c in range(1, NUM_CELLS + 1) if f"cell_{c}_V" in state]
    if not cells:
        return None
    lo, hi = min(cells), max(cells)
    return {"cell_min_V": lo, "cell_max_V": hi, "cell_mismatch_mV": round((hi - lo) * 1000)}


def _fmt(state, key, spec, unit=""):
    value = state.get(key)
    return "  --  " if value is None else f"{value:{spec}}{unit}"


def _on(state, key):
    value = state.get(key)
    return "?" if value is None else ("ON" if value else "off")


def render(state, seen, age_s):
    """Build the text table that the live view prints."""
    lines = []
    if age_s is None:
        lines.append("Waiting for BMS data on the CAN bus ...")
    else:
        lines.append(f"AGV battery (BMS)                      last data {age_s:4.1f} s ago")
    lines.append("-" * 66)
    lines.append(f"Pack voltage   {_fmt(state, 'pack_voltage_V', '8.2f', ' V'):>12}   "
                 f"State of charge {_fmt(state, 'soc_percent', '5d', ' %'):>10}")
    lines.append(f"Current (fast) {_fmt(state, 'fast_current_A', '8.2f', ' A'):>12}   "
                 f"Current (BQ)    {_fmt(state, 'bq_current_mA', '5d', ' mA'):>10}")
    lines.append(f"Temp battery   {_fmt(state, 'temp_pack_C', '8.1f', ' C'):>12}   "
                 f"Temp ambient    {_fmt(state, 'temp_ambient_C', '5.1f', ' C'):>10}")
    lines.append(f"Remaining cap. {_fmt(state, 'remaining_capacity_mAh', '8.0f', ' mAh'):>12}   "
                 f"Nominal cap.    {_fmt(state, 'nominal_capacity_mAh', '6.0f', ' mAh'):>10}")
    status = ", ".join(state.get("system_status", [])) or "--"
    lines.append(f"Status: {status}")
    lines.append(f"FETs: charge {_on(state, 'charge_fet_on')}, "
                 f"discharge {_on(state, 'discharge_fet_on')}, "
                 f"precharge ok {_on(state, 'precharge_ok')}")
    lines.append("Cells (V):")
    row = []
    for c in range(1, NUM_CELLS + 1):
        row.append(f"{c:2d}: {_fmt(state, f'cell_{c}_V', '.3f')}")
        if len(row) == 4:
            lines.append("   " + "   ".join(row))
            row = []
    if row:
        lines.append("   " + "   ".join(row))
    summary = cell_summary(state)
    if summary:
        lines.append(f"   min {summary['cell_min_V']:.3f} V   max {summary['cell_max_V']:.3f} V   "
                     f"mismatch {summary['cell_mismatch_mV']} mV")
    lines.append("Frames seen: " + "  ".join(f"{i:03X}:{k}" for i, k in sorted(seen.items())))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Show live BMS data from the CAN bus.")
    parser.add_argument("--channel", default="can0", help="CAN interface (default: can0)")
    parser.add_argument("--raw", action="store_true", help="print every frame instead of the table")
    args = parser.parse_args()

    import can  # python-can; imported here so decode() works without it

    bus = can.Bus(channel=args.channel, interface="socketcan")
    state, seen = {}, {}
    last_rx = None
    last_draw = 0.0
    print(f"Listening on {args.channel} ... (Ctrl+C to stop)")
    try:
        while True:
            msg = bus.recv(timeout=0.2)
            if msg is not None and not msg.is_error_frame and not msg.is_remote_frame:
                values = decode(msg.arbitration_id, msg.data)
                seen[msg.arbitration_id] = seen.get(msg.arbitration_id, 0) + 1
                last_rx = time.monotonic()
                state.update(values)
                if args.raw:
                    print(f"{msg.arbitration_id:03X} [{msg.dlc}] {msg.data.hex(' ').upper():<24} {values}")
            now = time.monotonic()
            if not args.raw and now - last_draw >= 1.0:
                age = None if last_rx is None else now - last_rx
                print("\033[2J\033[H" + render(state, seen, age), flush=True)
                last_draw = now
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        bus.shutdown()


if __name__ == "__main__":
    main()
