"""Tests for the robustness rules of the store (fake clock, no hardware)."""
from dataclasses import replace

from app.config import load_settings
from app.devices.base import Device
from app.devices.bms import BmsDevice
from app.model import Frame, Signal
from app.store import STARTUP_GRACE_S, Store

OK = {"mode": "live", "state": "ok", "detail": "can0"}

FRAMES = {
    0x171: bytes.fromhex("25AB000013000000"),
    0x172: bytes.fromhex("04013A003D1B7800"),
    0x176: bytes.fromhex("57AB5CABD200C800"),
    0x17C: bytes.fromhex("450E450E440E3F0E"),
    0x17D: bytes.fromhex("420E420E420E3D0E"),
    0x17E: bytes.fromhex("430E430E440E400E"),
    0x17F: bytes.fromhex("0000000000006601"),
}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(devices=None, **overrides):
    clock = Clock()
    settings = replace(load_settings(), offline_after_s=3, stale_after_s=10, alarm_hold_s=5,
                       history_interval_s=1, history_minutes=1, **overrides)
    return Store(devices or [BmsDevice()], settings, mono=clock), clock


def feed(store, ids=FRAMES):
    for can_id in ids:
        store.ingest(Frame(0.0, can_id, FRAMES[can_id]))


def ids(store):
    return [a["id"] for a in store.alarms]


def test_offline_alarm_after_grace_then_cleared_with_hold():
    store, clock = make()
    store.tick(1.0, OK)
    assert store.alarms == []                       # startup grace: no alarm yet
    clock.t += STARTUP_GRACE_S + 1
    store.tick(2.0, OK)
    assert ids(store) == ["bms.offline"] and store.alarms[0]["age"] is None
    feed(store)
    store.tick(3.0, OK)
    assert ids(store) == ["bms.offline"]            # still held (no flicker)
    clock.t += 6
    feed(store)
    store.tick(4.0, OK)
    assert store.alarms == []
    assert [e["type"] for e in store.events] == ["started", "raised", "cleared"]


def test_values_that_stop_updating_become_stale():
    store, clock = make()
    feed(store)
    store.tick(1.0, OK)
    assert store.values["bms.temp_pack"] == 21.0 and store.stale == []
    for _ in range(12):                              # only 0x171 keeps arriving
        clock.t += 1
        feed(store, [0x171])
    store.tick(2.0, OK)
    assert "bms.temp_pack" not in store.values       # outdated value is not shown any more
    assert "bms.temp_pack" in store.stale
    assert "bms.cell_min" not in store.values        # computed value needs fresh cells
    assert store.values["bms.pack_voltage"] == 43.813 and "bms.power" in store.values
    assert store.online("bms")
    assert "bms.stale" in ids(store)


def test_limit_alarm_names_the_signal_and_is_held():
    store, clock = make()
    feed(store)
    store.ingest(Frame(0.0, 0x172, bytes.fromhex("0401050032007800")))   # SOC 5 %
    store.tick(1.0, OK)
    alarm = next(a for a in store.alarms if a["id"] == "bms.soc")
    assert (alarm["level"], alarm["direction"], alarm["limit"], alarm["value"]) == ("alarm", "low", 10, 5)
    assert "below" in alarm["message"]
    feed(store)                                       # SOC back to 58 %
    clock.t += 1
    store.tick(2.0, OK)
    assert "bms.soc" in ids(store)                    # held for alarm_hold_s
    clock.t += 5
    feed(store)
    store.tick(3.0, OK)
    assert "bms.soc" not in ids(store)


def test_warning_escalates_to_alarm_in_event_log():
    store, clock = make()
    feed(store)
    store.ingest(Frame(0.0, 0x172, bytes.fromhex("040112003D1B7800")))   # SOC 18 % -> warning
    store.tick(1.0, OK)
    store.ingest(Frame(0.0, 0x172, bytes.fromhex("040105003D1B7800")))   # SOC 5 % -> alarm
    store.tick(2.0, OK)
    soc_events = [(e["type"], e["alarm"]["level"]) for e in store.events if e["alarm"] and e["alarm"]["id"] == "bms.soc"]
    assert soc_events == [("raised", "warning"), ("raised", "alarm")]


def test_source_and_recorder_problems_are_alarms():
    store, clock = make()
    feed(store)
    store.tick(1.0, {"mode": "live", "state": "error", "detail": "can0: Network is down"},
               {"state": "low_disk", "detail": "only 100 MB free"})
    assert {"source", "recorder"} <= set(ids(store))
    assert store.alarms[0]["level"] == "alarm"        # alarms are sorted before warnings


class BrokenDevice(Device):
    id, title = "broken", "Broken"
    signals = [Signal("x", "X")]

    def accepts(self, can_id):
        return True

    def decode(self, can_id, data):
        raise ValueError("bug in decoder")


def test_a_broken_decoder_does_not_stop_the_others():
    store, clock = make(devices=[BrokenDevice(), BmsDevice()])
    feed(store)
    store.tick(1.0, OK)
    assert store.decode_errors == len(FRAMES)
    assert store.values["bms.soc"] == 58


def test_history_and_csv_export():
    store, clock = make()
    for i in range(3):
        feed(store)
        clock.t += 1
        sample = store.tick(100.0 + i, OK)
        assert sample and sample["values"]["bms.soc"] == 58
    assert store.tick(103.0, OK) is None              # same second: no new point
    series = store.history_payload(5)["series"]["bms.pack_voltage"]
    assert [p[1] for p in series] == [43.813] * 3
    lines = store.export_csv(5).strip().splitlines()
    assert lines[0].startswith("time_utc,unix_time,") and "bms.soc [%]" in lines[0]
    assert len(lines) == 4 and lines[1].startswith("1970-01-01T00:01:40Z,100.0,")


def test_offline_device_gives_empty_history_points():
    store, clock = make()
    feed(store)
    clock.t += 5                                       # silent for 5 s -> offline
    sample = store.tick(1.0, OK)
    assert sample["values"]["bms.soc"] is None


def test_value_alarms_of_an_offline_device_are_dropped_not_cleared():
    store, clock = make()
    feed(store)
    store.ingest(Frame(0.0, 0x172, bytes.fromhex("040105003D1B7800")))   # SOC 5 % -> alarm
    store.tick(1.0, OK)
    assert "bms.soc" in ids(store)
    clock.t += 20                                      # battery silent -> offline
    store.tick(2.0, OK)
    assert ids(store) == ["bms.offline"]
    types = [(e["type"], e["alarm"]["id"]) for e in store.events if e["alarm"]]
    assert ("cleared", "bms.soc") not in types and ("raised", "bms.offline") in types
