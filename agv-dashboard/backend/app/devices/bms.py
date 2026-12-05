"""Battery management system (BMS) of the AGV.

Protocol: "BMS CAN Parameter V1.09", corrected with the real recordings from
30 Nov 2026 (Data/recordings/2026-11-30). Bus: 500 kbit/s, 11-bit IDs, little endian.

What the real AGV battery sends (about every 190 ms):
  0x171  pack voltage (1 mV/digit - the PDF says 0.0078125 V, the real data is mV),
         current (0.03125 A/digit, discharge negative), FET/status bits
  0x172  system status flags, SOC %, remaining capacity (10 mAh/digit),
         nominal capacity (1 Ah/digit)
  0x176  U batt / U terminal (mV), pack + ambient temperature (0.1 C/digit)
  0x17C..0x17E  cell voltages 1-12 (mV);  0x17F  cells 13/14, BQ current (mA), event counter
  0x100  multiplexed info frames sent BY the BMS (byte 0 = info id):
         0x02 BMS clock, 0x09 PIC software + charge cycles, 0x14 MSP software,
         0x15 serial number, 0x16 pack type ("12S1P"), 0x18 operating hours
The PDF messages 0x064 / 0x173 / 0x174 are not sent by this battery.
This module only decodes - nothing is ever sent to the BMS.

Text values that the dashboard must translate are sent as language-neutral
codes ("charging", "idle_charge,power_on"), never as finished sentences.
"""
from typing import Any

from ..model import Signal
from .base import Device

NUM_CELLS = 12

STATUS_FLAGS = {
    0x001: "charging",
    0x002: "discharging",
    0x004: "idle_charge",
    0x008: "power_off",
    0x010: "going_to_sleep",
    0x020: "workshop_mode",
    0x040: "collision",
    0x080: "idle_discharge",
    0x100: "power_on",
    0x200: "recuperating",
}

# Current threshold (A) below which the battery counts as idle.
IDLE_CURRENT_A = 0.3

# Limits for NMC Li-ion cells (12S). Adjust if the cell chemistry differs.
CELL_LIMITS = dict(alarm_low=3.0, warn_low=3.3, warn_high=4.15, alarm_high=4.2)


def _u16(d: bytes, i: int) -> int:
    return d[i] | (d[i + 1] << 8)


def _s16(d: bytes, i: int) -> int:
    v = _u16(d, i)
    return v - 0x10000 if v & 0x8000 else v


def _ascii(d: bytes) -> str:
    out = []
    for b in d:
        if b in (0x00, 0xFF):
            break
        out.append(chr(b) if 32 <= b < 127 else "?")
    return "".join(out).strip()


def _signals() -> list[Signal]:
    s = [
        # --- pack overview
        Signal("soc", "State of charge", "%", "pack", precision=0, history=True,
               warn_low=20, alarm_low=10, label_de="Ladezustand"),
        Signal("pack_voltage", "Pack voltage", "V", "pack", precision=2, history=True,
               alarm_low=36.0, warn_low=38.4, warn_high=49.8, alarm_high=50.4, label_de="Packspannung"),
        Signal("current", "Pack current", "A", "pack", precision=2, history=True,
               description="Positive = charging, negative = discharging", label_de="Packstrom"),
        Signal("power", "Power", "W", "pack", precision=0, history=True, label_de="Leistung"),
        Signal("state", "Battery state", "", "pack", kind="enum", label_de="Batteriezustand"),
        Signal("remaining_ah", "Remaining capacity", "Ah", "pack", precision=2, history=True,
               label_de="Restkapazität"),
        Signal("nominal_ah", "Nominal capacity", "Ah", "pack", precision=0, label_de="Nennkapazität"),
        Signal("time_to_empty_h", "Time to empty", "h", "pack", precision=1, label_de="Restlaufzeit"),
        Signal("time_to_full_h", "Time to full", "h", "pack", precision=1, label_de="Zeit bis voll"),
        Signal("ubatt", "Battery voltage (MSP)", "V", "pack", precision=3, label_de="Batteriespannung (MSP)"),
        Signal("terminal_voltage", "Terminal voltage", "V", "pack", precision=3, label_de="Klemmenspannung"),
        Signal("bq_current", "Current (BQ)", "A", "pack", precision=3, label_de="Strom (BQ)"),
        # --- temperatures
        Signal("temp_pack", "Battery temperature", "°C", "temperature", precision=1, history=True,
               alarm_low=0, warn_low=5, warn_high=45, alarm_high=55, label_de="Batterietemperatur"),
        Signal("temp_ambient", "Ambient temperature", "°C", "temperature", precision=1, history=True,
               warn_high=40, alarm_high=50, label_de="Umgebungstemperatur"),
        # --- cells (the limits sit on the single cells, so an alarm names the cell)
        Signal("cell_min", "Lowest cell", "V", "cells", precision=3, history=True, label_de="Niedrigste Zelle"),
        Signal("cell_max", "Highest cell", "V", "cells", precision=3, history=True, label_de="Höchste Zelle"),
        Signal("cell_avg", "Average cell", "V", "cells", precision=3, label_de="Mittlere Zellspannung"),
        Signal("cell_mismatch_mv", "Cell mismatch", "mV", "cells", precision=0, history=True,
               warn_high=30, alarm_high=60, label_de="Zelldifferenz"),
        Signal("cell_min_index", "Lowest cell no.", "", "cells", precision=0, label_de="Nr. der niedrigsten Zelle"),
        Signal("cell_max_index", "Highest cell no.", "", "cells", precision=0, label_de="Nr. der höchsten Zelle"),
    ]
    s += [Signal(f"cell_{i}", f"Cell {i}", "V", "cells", precision=3, label_de=f"Zelle {i}", **CELL_LIMITS)
          for i in range(1, NUM_CELLS + 1)]
    s += [
        # --- switches / status
        Signal("fet_charge", "Charge FET", "", "status", kind="bool", label_de="Lade-FET"),
        Signal("fet_discharge", "Discharge FET", "", "status", kind="bool", label_de="Entlade-FET"),
        Signal("motor_connected", "Motor connected", "", "status", kind="bool", label_de="Motor verbunden"),
        Signal("charger_connected", "Charger connected", "", "status", kind="bool", label_de="Ladegerät verbunden"),
        Signal("precharge_ok", "Precharge OK", "", "status", kind="bool", label_de="Vorladung OK"),
        Signal("status_flags", "System status", "", "status", kind="flags", label_de="Systemstatus"),
        Signal("status_raw", "System status (raw)", "", "status", precision=0, label_de="Systemstatus (roh)"),
        # --- battery information
        Signal("pack_type", "Pack type", "", "info", kind="text", label_de="Packtyp"),
        Signal("serial", "Serial number", "", "info", kind="text", label_de="Seriennummer"),
        Signal("sw_msp", "Software (MSP)", "", "info", kind="text", label_de="Software (MSP)"),
        Signal("sw_pic", "Software (PIC)", "", "info", kind="text", label_de="Software (PIC)"),
        Signal("charge_cycles", "Charge cycles", "", "info", precision=1, label_de="Ladezyklen"),
        Signal("hours_discharge", "Hours discharging", "h", "info", precision=1, label_de="Entladestunden"),
        Signal("hours_charge", "Hours charging", "h", "info", precision=1, label_de="Ladestunden"),
        Signal("hours_idle", "Hours idle", "h", "info", precision=1, label_de="Ruhestunden"),
        Signal("event_count", "Event counter", "", "info", precision=0, label_de="Ereigniszähler"),
        Signal("bms_clock", "BMS clock", "", "info", kind="text", label_de="BMS-Uhr"),
        Signal("info_17", "Info 0x17 (raw)", "", "diagnostics", kind="text", label_de="Info 0x17 (roh)"),
        Signal("info_1b", "Info 0x1B (raw)", "", "diagnostics", kind="text", label_de="Info 0x1B (roh)"),
        Signal("info_25", "Info 0x25 (raw)", "", "diagnostics", kind="text", label_de="Info 0x25 (roh)"),
    ]
    return s


class BmsDevice(Device):
    id = "bms"
    title = "Battery (BMS)"
    title_de = "Batterie (BMS)"
    signals = _signals()

    _IDS = {0x100, 0x171, 0x172, 0x176, 0x17C, 0x17D, 0x17E, 0x17F}

    def accepts(self, can_id: int) -> bool:
        return can_id in self._IDS

    def decode(self, can_id: int, d: bytes) -> dict[str, Any]:
        n = len(d)
        if can_id == 0x171 and n >= 5:
            b = d[4]
            return {
                "pack_voltage": _u16(d, 0) / 1000,
                "current": _s16(d, 2) * 0.03125,
                "fet_charge": bool(b & 0x01),
                "fet_discharge": bool(b & 0x02),
                "motor_connected": bool(b & 0x04),
                "charger_connected": bool(b & 0x08),
                "precharge_ok": bool(b & 0x10),
            }
        if can_id == 0x172 and n >= 8:
            raw = _u16(d, 0)
            return {
                "status_raw": raw,
                "status_flags": ",".join(code for bit, code in STATUS_FLAGS.items() if raw & bit),
                "soc": d[2],
                "remaining_ah": _u16(d, 4) / 100,
                "nominal_ah": _u16(d, 6),
            }
        if can_id == 0x176 and n >= 8:
            return {
                "ubatt": _u16(d, 0) / 1000,
                "terminal_voltage": _u16(d, 2) / 1000,
                "temp_pack": _s16(d, 4) / 10,
                "temp_ambient": _s16(d, 6) / 10,
            }
        if can_id in (0x17C, 0x17D, 0x17E) and n >= 8:
            first = 1 + 4 * (can_id - 0x17C)
            return {f"cell_{first + i}": _u16(d, 2 * i) / 1000
                    for i in range(4) if first + i <= NUM_CELLS}
        if can_id == 0x17F and n >= 8:
            return {"bq_current": _s16(d, 4) / 1000, "event_count": _u16(d, 6)}
        if can_id == 0x100 and n >= 1:
            return self._decode_info(d)
        return {}

    @staticmethod
    def _decode_info(d: bytes) -> dict[str, Any]:
        mux, n = d[0], len(d)
        if mux == 0x02 and n >= 8:
            sec, minute, hour, day, month, year = d[1], d[2], d[3], d[5], d[6], 2000 + d[7]
            return {"bms_clock": f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}:{sec:02d}"}
        if mux == 0x09 and n >= 5:
            return {"sw_pic": f"{d[1]}.{d[2]:02d}", "charge_cycles": _u16(d, 3) / 10}
        if mux == 0x14 and n >= 3:
            return {"sw_msp": f"{d[1]:02d}.{d[2]:02d}"}
        if mux == 0x15:
            return {"serial": _ascii(d[1:])}
        if mux == 0x16:
            return {"pack_type": _ascii(d[1:])}
        if mux == 0x18 and n >= 7:
            return {"hours_discharge": _u16(d, 1) / 10,
                    "hours_charge": _u16(d, 3) / 10,
                    "hours_idle": _u16(d, 5) / 10}
        if mux in (0x17, 0x1B, 0x25):
            return {f"info_{mux:02x}": d[1:].hex(" ").upper()}
        return {}

    def derive(self, v: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        voltage, current = v.get("pack_voltage", v.get("ubatt")), v.get("current")
        if voltage is not None and current is not None:
            out["power"] = voltage * current
        if current is not None:
            if current > IDLE_CURRENT_A:
                out["state"] = "charging"
            elif current < -IDLE_CURRENT_A:
                out["state"] = "discharging"
            elif v.get("charger_connected"):
                out["state"] = "charger_connected"
            else:
                out["state"] = "idle"
            remaining, nominal = v.get("remaining_ah"), v.get("nominal_ah")
            if remaining is not None and current < -IDLE_CURRENT_A:
                out["time_to_empty_h"] = remaining / -current
            if remaining is not None and nominal and current > IDLE_CURRENT_A:
                out["time_to_full_h"] = max(nominal - remaining, 0) / current
        cells = [(i, v[f"cell_{i}"]) for i in range(1, NUM_CELLS + 1)
                 if isinstance(v.get(f"cell_{i}"), (int, float)) and v[f"cell_{i}"] > 0]
        if len(cells) == NUM_CELLS:  # only when every cell is fresh, otherwise min/max would mislead
            lo = min(cells, key=lambda c: c[1])
            hi = max(cells, key=lambda c: c[1])
            out.update({
                "cell_min": lo[1], "cell_min_index": lo[0],
                "cell_max": hi[1], "cell_max_index": hi[0],
                "cell_avg": sum(c[1] for c in cells) / len(cells),
                "cell_mismatch_mv": round((hi[1] - lo[1]) * 1000),
            })
        return out
