"""Decoder tests with real frames from the 30 Nov 2026 recording.
Expected values come from the team's own decoder output (decoded.jsonl)
and the BatteryDataViewer screenshot.   Run:  python -m pytest tests
"""
from app.devices.bms import BmsDevice
from app.sources import parse_candump_line

REAL_FRAMES = """
(1796039441.043394) can0 17F#0000000000006601
(1796039441.053636) can0 171#25AB000013000000
(1796039441.063933) can0 172#04013A003D1B7800
(1796039441.073318) can0 176#57AB5CABD200C800
(1796039441.083307) can0 100#1631325331500000
(1796039441.103335) can0 100#1402080C00000000
(1796039441.123540) can0 100#0903042202010000
(1796039441.163424) can0 100#1530303030303030
(1796039441.193310) can0 17C#450E450E440E3F0E
(1796039441.203370) can0 17D#420E420E420E3D0E
(1796039441.213360) can0 17E#430E430E440E400E
(1796039441.363320) can0 100#0213051719190B2F
(1796039441.500000) can0 100#187C011600977E00
(1796039441.600000) can0 171#22ABFFFF13000000
"""


def decode_all():
    dev, values = BmsDevice(), {}
    for line in REAL_FRAMES.strip().splitlines():
        ts, can_id, data = parse_candump_line(line)
        assert dev.accepts(can_id)
        values.update(dev.decode(can_id, data))
    values.update(dev.derive(values))
    return values


def test_pack_values():
    v = decode_all()
    assert v["pack_voltage"] == 43.810          # 0xAB22 mV (last 0x171 frame)
    assert abs(v["current"] - (-0.03125)) < 1e-9
    assert v["soc"] == 58
    assert v["remaining_ah"] == 69.73
    assert v["nominal_ah"] == 120
    assert v["ubatt"] == 43.863 and v["terminal_voltage"] == 43.868
    assert v["temp_pack"] == 21.0 and v["temp_ambient"] == 20.0
    assert abs(v["power"] - 43.81 * -0.03125) < 1e-6
    assert v["state"] == "idle"
    assert "time_to_empty_h" not in v and "time_to_full_h" not in v


def test_status_bits():
    v = decode_all()
    assert v["fet_charge"] and v["fet_discharge"] and v["precharge_ok"]
    assert not v["charger_connected"] and not v["motor_connected"]
    assert v["status_raw"] == 260
    assert v["status_flags"] == "idle_charge,power_on"   # language-neutral codes


def test_cells():
    v = decode_all()
    assert [v[f"cell_{i}"] for i in range(1, 5)] == [3.653, 3.653, 3.652, 3.647]
    assert v["cell_min"] == 3.645 and v["cell_min_index"] == 8
    assert v["cell_max"] == 3.653
    assert v["cell_mismatch_mv"] == 8
    assert "cell_13" not in v


def test_cell_statistics_need_all_cells():
    dev = BmsDevice()
    some = {f"cell_{i}": 3.6 for i in range(1, 9)}        # cells 9-12 missing (stale)
    assert "cell_min" not in dev.derive(some)


def test_info_frames():
    v = decode_all()
    assert v["pack_type"] == "12S1P"
    assert v["serial"] == "0000000"
    assert v["sw_msp"] == "02.08"            # matches BatteryDataViewer "Software-Version 02.08"
    assert v["sw_pic"] == "3.04"
    assert v["charge_cycles"] == 54.6
    assert (v["hours_discharge"], v["hours_charge"], v["hours_idle"]) == (38.0, 2.2, 3240.7)
    assert v["event_count"] == 358
    assert v["bms_clock"] == "2047-11-25 23:05:19"


def test_states_and_estimates():
    dev = BmsDevice()
    base = {"pack_voltage": 44.0, "remaining_ah": 60.0, "nominal_ah": 120}
    d = dev.derive({**base, "current": -20.0})
    assert d["state"] == "discharging" and d["time_to_empty_h"] == 3.0
    c = dev.derive({**base, "current": 30.0})
    assert c["state"] == "charging" and c["time_to_full_h"] == 2.0
    assert dev.derive({**base, "current": 0.0, "charger_connected": True})["state"] == "charger_connected"
    assert "state" not in dev.derive(base)        # no current -> no state


def test_short_and_unknown_frames_are_ignored():
    dev = BmsDevice()
    assert dev.decode(0x171, b"\x01\x02") == {}
    assert dev.decode(0x172, b"") == {}
    assert dev.decode(0x100, b"\x99\x00") == {}
    assert not dev.accepts(0x7FF)


def test_parse_ignores_garbage():
    assert parse_candump_line("hello") is None
    assert parse_candump_line("(1.0) can0 1F#ZZ") is None
    assert parse_candump_line("(1.0) can0 123#ABC") is None      # odd number of hex digits
