"""
Offline test: encode the screenshot values with the simulator, decode them
with the decoder, and check that we get the screenshot values back.
Runs anywhere (no CAN hardware needed):  python test_bms_decoder.py
"""
from bms_decoder import cell_summary, decode
from bms_simulator import SCREENSHOT_VALUES, build_frames


def decode_all():
    state = {}
    for can_id, data in build_frames():
        state.update(decode(can_id, data))
    return state


def test_screenshot_values_round_trip():
    s = decode_all()
    assert abs(s["pack_voltage_V"] - 43.72) < 0.01
    assert s["soc_percent"] == 55
    assert abs(s["fast_current_A"] - (-0.02)) < 0.001
    assert s["bq_current_mA"] == 0
    assert abs(s["temp_pack_C"] - 21.0) < 0.01
    assert abs(s["temp_ambient_C"] - 21.3) < 0.01
    for i, mv in enumerate(SCREENSHOT_VALUES["cells_mV"], start=1):
        assert abs(s[f"cell_{i}_V"] - mv / 1000) < 1e-9
    assert "cell_13_V" not in s  # 12S battery: cells 13/14 are ignored
    assert cell_summary(s)["cell_mismatch_mV"] == 6  # "Cell Mismatch 6 mV" in the screenshot
    assert s["precharge_ok"] and s["discharge_fet_on"] and s["charge_fet_on"]
    assert s["system_status"] == ["idle (discharge)", "power on"]


def test_negative_current_and_unknown_id():
    # 0x171 with current raw -32 -> -1.0 A (discharge)
    assert abs(decode(0x171, bytes([0, 0, 0xE0, 0xFF, 0, 0, 0, 0]))["pack_current_A"] + 1.0) < 1e-9
    assert decode(0x7FF, bytes(8)) == {}


if __name__ == "__main__":
    test_screenshot_values_round_trip()
    test_negative_current_and_unknown_id()
    print("All tests passed.")
