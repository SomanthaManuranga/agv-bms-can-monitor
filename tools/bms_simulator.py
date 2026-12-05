"""
Fake BMS for testing at home - sends the same CAN messages as the real battery.
The values are taken from the BatteryDataViewer screenshot (43.72 V, 55 %, ...).

Run on the Raspberry Pi (PCAN-View must be connected on the laptop, because
CAN needs a second device that confirms every message):
    python3 bms_simulator.py

Safety: this program never sends ID 0x100 (the command channel of the BMS).
Only use it on the test bench, NOT while the real battery is connected.
"""
import argparse
import struct
import time

# Values shown in the BatteryDataViewer screenshot
SCREENSHOT_VALUES = {
    "pack_voltage_V": 43.72,
    "current_A": -0.020,            # -20 mA (discharge = negative)
    "bq_current_mA": 0,
    "soc_percent": 55,
    "max_discharge_current_A": 60,  # not in the screenshot, example value
    "temp_pack_C": 21.0,
    "temp_ambient_C": 21.3,
    "remaining_capacity_mAh": 65830,
    "nominal_capacity_mAh": 120000,
    "cells_mV": [3644, 3645, 3644, 3639, 3643, 3642, 3642, 3639, 3643, 3642, 3643, 3640],
}

FORBIDDEN_ID = 0x100


def _u16(value):
    """Clamp to 0..65535 and pack as 2 bytes, low byte first."""
    return struct.pack("<H", max(0, min(65535, int(round(value)))))


def _s16(value):
    """Clamp to -32768..32767 and pack as 2 bytes, low byte first."""
    return struct.pack("<h", max(-32768, min(32767, int(round(value)))))


def build_frames(v=SCREENSHOT_VALUES):
    """Return a list of (can_id, data bytes) - one full cycle of BMS messages."""
    cells = list(v["cells_mV"]) + [0] * (14 - len(v["cells_mV"]))  # protocol has 14 slots

    # 0x064: fast current (10 mA/digit), max discharge current, SOC, status bits
    status_064 = 0x01 | 0x02 | 0x04  # precharge ok, discharge FET on, recuperation allowed
    f064 = _s16(v["current_A"] / 0.01) + bytes([v["max_discharge_current_A"], v["soc_percent"], status_064, 0, 0, 0])

    # 0x171: pack voltage (0.0078125 V/digit), current (0.03125 A/digit), FET status
    fet_171 = 0x01 | 0x02 | 0x10  # charge FET, discharge FET, precharge successful
    f171 = _u16(v["pack_voltage_V"] / 0.0078125) + _s16(v["current_A"] / 0.03125) + bytes([fet_171, 0, 0, 0])

    # 0x172: system status, SOC, power status, remaining and nominal capacity (mAh)
    # Note: 65830 and 120000 do not fit in 16 bits -> clamped to 65535 here.
    sys_status = 0x100 | 0x080  # power on, idle (discharge)
    f172 = (_u16(sys_status) + bytes([v["soc_percent"], 0])
            + _u16(v["remaining_capacity_mAh"]) + _u16(v["nominal_capacity_mAh"]))

    # 0x173 / 0x174: coarse cell voltages (0.03125 V/digit, 1 byte each)
    coarse = bytes(max(0, min(255, round(mv / 1000 / 0.03125))) if mv else 0 for mv in cells)
    f173 = coarse[0:8]
    f174 = coarse[8:14] + b"\x00\x00"

    # 0x176: U batt and U terminal (mV), pack and ambient temperature (0.1 C/digit)
    u_mv = v["pack_voltage_V"] * 1000
    f176 = _u16(u_mv) + _u16(u_mv - 20) + _s16(v["temp_pack_C"] * 10) + _s16(v["temp_ambient_C"] * 10)

    # 0x17C..0x17F: exact cell voltages (1 mV/digit), 0x17F also carries the BQ current
    f17c = b"".join(_u16(mv) for mv in cells[0:4])
    f17d = b"".join(_u16(mv) for mv in cells[4:8])
    f17e = b"".join(_u16(mv) for mv in cells[8:12])
    f17f = _u16(cells[12]) + _u16(cells[13]) + _s16(v["bq_current_mA"]) + b"\x00\x00"

    frames = [(0x064, f064), (0x171, f171), (0x172, f172), (0x173, f173), (0x174, f174),
              (0x176, f176), (0x17C, f17c), (0x17D, f17d), (0x17E, f17e), (0x17F, f17f)]
    assert all(can_id != FORBIDDEN_ID for can_id, _ in frames)
    return frames


def main():
    parser = argparse.ArgumentParser(description="Send fake BMS messages for testing.")
    parser.add_argument("--channel", default="can0", help="CAN interface (default: can0)")
    parser.add_argument("--period", type=float, default=0.1, help="seconds between cycles (default 0.1)")
    parser.add_argument("--count", type=int, default=0, help="stop after N cycles (0 = run forever)")
    args = parser.parse_args()

    import can  # python-can

    bus = can.Bus(channel=args.channel, interface="socketcan")
    frames = build_frames()
    print(f"Fake BMS sending on {args.channel} every {args.period} s ... (Ctrl+C to stop)")
    cycles = 0
    try:
        while args.count == 0 or cycles < args.count:
            for can_id, data in frames:
                msg = can.Message(arbitration_id=can_id, data=data, is_extended_id=False)
                try:
                    bus.send(msg, timeout=0.2)
                except can.CanError as err:
                    print(f"Send failed ({err}). Is PCAN-View connected at 500 kbit/s? "
                          "CAN needs a second device to confirm messages.")
                    time.sleep(1)
                    break
            cycles += 1
            time.sleep(args.period)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        bus.shutdown()


if __name__ == "__main__":
    main()
