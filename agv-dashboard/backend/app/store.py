"""Central state: latest values, freshness, trend history, alarms, event log, statistics.

Robustness rules implemented here:
  * every decoded value has its own timestamp; a value that stops updating is
    reported as stale and is no longer shown or used in computed values
  * online / stale detection uses the monotonic clock, so a jump of the system
    clock (NTP on the Pi) cannot fake an "offline" or hide one
  * an alarm stays visible for a hold time after it cleared (no flicker)
  * raised / cleared alarms are written to an event log with a time stamp
  * a broken frame or a bug in one decoder never stops the acquisition
"""
import csv
import io
import math
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from .config import Settings
from .devices.base import Device
from .model import Frame, Signal

VERSION = "1.1"
EVENT_LOG_SIZE = 200
STARTUP_GRACE_S = 5.0     # no "offline" alarm in the first seconds after the start
_LEVEL_ORDER = {"alarm": 0, "warning": 1}


def _clean(value: Any) -> Any:
    """Make a value safe for JSON (no NaN / infinity, short floats)."""
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return round(value, 4) if math.isfinite(value) else None
    return str(value)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class Store:
    def __init__(self, devices: list[Device], settings: Settings,
                 mono: Callable[[], float] = time.monotonic):
        self.devices = devices
        self.settings = settings
        self._mono = mono
        self._started = mono()
        self.meta: dict[str, Signal] = {f"{d.id}.{s.key}": s for d in devices for s in d.signals}
        self.decoded: dict[str, dict[str, Any]] = {d.id: {} for d in devices}
        self.decoded_at: dict[str, dict[str, float]] = {d.id: {} for d in devices}
        self.last_seen: dict[str, Optional[float]] = {d.id: None for d in devices}
        points = max(1, int(settings.history_minutes * 60 / settings.history_interval_s))
        self.history: dict[str, deque] = {k: deque(maxlen=points) for k, s in self.meta.items() if s.history}
        self.frames_total = 0
        self.decode_errors = 0
        self.id_counts: dict[int, int] = {}
        self.id_rates: dict[int, float] = {}
        self._rate_counts: dict[int, int] = {}
        self._rate_time: Optional[float] = None
        self._last_sample: Optional[float] = None
        # results of the last tick()
        self.values: dict[str, Any] = {}
        self.stale: list[str] = []
        self.alarms: list[dict] = []
        self._alarm_state: dict[str, dict] = {}
        self.events: deque = deque(maxlen=EVENT_LOG_SIZE)
        self.event_seq = 0
        self._add_event(time.time(), "started", None)

    # ------------------------------------------------------------------ input
    def ingest(self, frame: Frame) -> None:
        now = self._mono()
        self.frames_total += 1
        self.id_counts[frame.can_id] = self.id_counts.get(frame.can_id, 0) + 1
        for dev in self.devices:
            if not dev.accepts(frame.can_id):
                continue
            try:
                decoded = dev.decode(frame.can_id, frame.data)
            except Exception:
                self.decode_errors += 1
                continue
            if not decoded:
                continue
            self.decoded[dev.id].update(decoded)
            stamps = self.decoded_at[dev.id]
            for key in decoded:
                stamps[key] = now
            self.last_seen[dev.id] = now

    # ---------------------------------------------------------------- helpers
    def online(self, device_id: str, now_m: Optional[float] = None) -> bool:
        seen = self.last_seen.get(device_id)
        now_m = self._mono() if now_m is None else now_m
        return seen is not None and now_m - seen <= self.settings.offline_after_s

    def _collect(self, now_m: float) -> tuple[dict[str, Any], list[str]]:
        """Fresh values of all devices (+ computed values) and the list of stale keys."""
        values: dict[str, Any] = {}
        stale: list[str] = []
        for dev in self.devices:
            fresh: dict[str, Any] = {}
            stamps = self.decoded_at[dev.id]
            for key, value in self.decoded[dev.id].items():
                if now_m - stamps[key] <= self.settings.stale_after_s:
                    fresh[key] = value
                else:
                    stale.append(f"{dev.id}.{key}")
            try:
                derived = dev.derive(fresh)
            except Exception:
                self.decode_errors += 1
                derived = {}
            for key, value in {**fresh, **derived}.items():
                values[f"{dev.id}.{key}"] = _clean(value)
        return values, stale

    def _update_rates(self, now_m: float) -> None:
        if self._rate_time is None:
            self._rate_time, self._rate_counts = now_m, dict(self.id_counts)
            return
        dt = now_m - self._rate_time
        if dt < 1.0:
            return
        self.id_rates = {cid: (cnt - self._rate_counts.get(cid, 0)) / dt for cid, cnt in self.id_counts.items()}
        self._rate_time, self._rate_counts = now_m, dict(self.id_counts)

    # ----------------------------------------------------------------- alarms
    def _title(self, device_id: str) -> str:
        return next((d.title for d in self.devices if d.id == device_id), device_id)

    def _message(self, alarm: dict) -> str:
        """English text for API users. The dashboard builds its own (EN/DE) text."""
        kind = alarm["kind"]
        if kind == "limit":
            sig = self.meta[alarm["signal"]]
            word = "below" if alarm["direction"] == "low" else "above"
            return (f"{sig.label} {alarm['value']:.{sig.precision}f} {sig.unit} "
                    f"({word} {alarm['limit']:g} {sig.unit})").replace("  ", " ")
        if kind == "offline":
            age = alarm.get("age")
            detail = "no data received yet" if age is None else f"no data for {age} s"
            return f"{self._title(alarm['device'])} offline ({detail})"
        if kind == "stale":
            return f"{self._title(alarm['device'])}: {alarm['count']} values are not updating"
        if kind == "recorder":
            return f"Recording problem: {alarm.get('detail', '')}"
        return f"CAN interface problem: {alarm.get('detail', '')}"

    def _raw_alarms(self, now_m: float, source_status: dict, recorder_status: Optional[dict]) -> list[dict]:
        raw: list[dict] = []
        if source_status.get("state") == "error":
            raw.append({"id": "source", "kind": "source", "level": "alarm",
                        "detail": source_status.get("detail", "")})
        if recorder_status and recorder_status.get("state") in ("error", "low_disk"):
            raw.append({"id": "recorder", "kind": "recorder", "level": "warning",
                        "reason": recorder_status["state"], "detail": recorder_status.get("detail", "")})
        for dev in self.devices:
            if not self.online(dev.id, now_m):
                seen = self.last_seen[dev.id]
                if seen is None and now_m - self._started < STARTUP_GRACE_S:
                    continue
                raw.append({"id": f"{dev.id}.offline", "kind": "offline", "level": "alarm", "device": dev.id,
                            "age": None if seen is None else int(now_m - seen)})
                continue
            for sig in dev.signals:
                key = f"{dev.id}.{sig.key}"
                result = sig.check(self.values.get(key))
                if result:
                    level, direction, limit = result
                    raw.append({"id": key, "kind": "limit", "level": level, "device": dev.id, "signal": key,
                                "value": self.values[key], "direction": direction, "limit": limit})
            dev_stale = [k for k in self.stale if k.startswith(dev.id + ".")]
            if dev_stale:
                raw.append({"id": f"{dev.id}.stale", "kind": "stale", "level": "warning", "device": dev.id,
                            "signals": dev_stale[:6], "count": len(dev_stale)})
        return raw

    def _add_event(self, now_wall: float, kind: str, alarm: Optional[dict]) -> None:
        self.event_seq += 1
        self.events.append({"seq": self.event_seq, "t": round(now_wall, 1), "type": kind,
                            "alarm": dict(alarm) if alarm else None})

    def _evaluate_alarms(self, now_wall: float, now_m: float, source_status: dict,
                         recorder_status: Optional[dict]) -> None:
        active_ids = set()
        for alarm in self._raw_alarms(now_m, source_status, recorder_status):
            active_ids.add(alarm["id"])
            alarm["message"] = self._message(alarm)
            state = self._alarm_state.get(alarm["id"])
            if state is None:
                alarm["since"] = round(now_wall, 1)
                self._alarm_state[alarm["id"]] = {"alarm": alarm, "last_true": now_m}
                self._add_event(now_wall, "raised", alarm)
                continue
            alarm["since"] = state["alarm"]["since"]
            escalated = _LEVEL_ORDER[alarm["level"]] < _LEVEL_ORDER[state["alarm"]["level"]]
            state["alarm"], state["last_true"] = alarm, now_m
            if escalated:
                self._add_event(now_wall, "raised", alarm)
        for alarm_id, state in list(self._alarm_state.items()):
            if alarm_id in active_ids:
                continue
            alarm = state["alarm"]
            # A value alarm that vanishes because its device went offline is not
            # "cleared" - we simply do not know the value any more.
            unknown = alarm["kind"] in ("limit", "stale") and not self.online(alarm["device"], now_m)
            if unknown:
                del self._alarm_state[alarm_id]
            elif now_m - state["last_true"] >= self.settings.alarm_hold_s:
                del self._alarm_state[alarm_id]
                self._add_event(now_wall, "cleared", alarm)
        self.alarms = sorted((s["alarm"] for s in self._alarm_state.values()),
                             key=lambda a: (_LEVEL_ORDER[a["level"]], a["since"]))

    # ------------------------------------------------------------------- tick
    def tick(self, now_wall: float, source_status: dict, recorder_status: Optional[dict] = None) -> Optional[dict]:
        """Call regularly (a few times per second). Refreshes values, stale list and
        alarms; stores one history point per interval and returns it (else None)."""
        now_m = self._mono()
        self._update_rates(now_m)
        self.values, self.stale = self._collect(now_m)
        self._evaluate_alarms(now_wall, now_m, source_status, recorder_status)
        if self._last_sample is not None and now_m - self._last_sample < self.settings.history_interval_s:
            return None
        self._last_sample = now_m
        point: dict[str, Any] = {}
        for key, series in self.history.items():
            value = self.values.get(key) if self.online(key.split(".", 1)[0], now_m) else None
            if not _is_number(value):
                value = None
            series.append((round(now_wall, 3), value))
            point[key] = value
        return {"t": round(now_wall, 3), "values": point}

    # ----------------------------------------------------------------- output
    def snapshot(self, now_wall: float, source_status: dict, recorder_status: Optional[dict] = None) -> dict:
        now_m = self._mono()
        return {
            "type": "snapshot",
            "server_time": round(now_wall, 3),
            "source": source_status,
            "recorder": recorder_status or {"state": "off"},
            "devices": {
                d.id: {
                    "title": d.title,
                    "title_de": d.title_de or d.title,
                    "online": self.online(d.id, now_m),
                    "last_seen_age": None if self.last_seen[d.id] is None else round(now_m - self.last_seen[d.id], 2),
                } for d in self.devices
            },
            "values": self.values,
            "stale": self.stale,
            "alarms": self.alarms,
            "event_seq": self.event_seq,
            "stats": {
                "frames_total": self.frames_total,
                "decode_errors": self.decode_errors,
                "ids": {f"{cid:03X}": {"count": cnt, "rate": round(self.id_rates.get(cid, 0.0), 1)}
                        for cid, cnt in sorted(self.id_counts.items())},
            },
        }

    def events_payload(self, limit: int = 50) -> dict:
        return {"event_seq": self.event_seq, "events": list(self.events)[-limit:][::-1]}

    def history_payload(self, minutes: float) -> dict:
        points = max(1, int(minutes * 60 / self.settings.history_interval_s))
        return {
            "interval_s": self.settings.history_interval_s,
            "series": {key: list(series)[-points:] for key, series in self.history.items()},
        }

    def export_csv(self, minutes: float) -> str:
        """Trend history as CSV (one row per history point, UTC time)."""
        points = max(1, int(minutes * 60 / self.settings.history_interval_s))
        keys = list(self.history)
        columns = [list(self.history[k])[-points:] for k in keys]
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["time_utc", "unix_time"] + [f"{k} [{self.meta[k].unit}]" if self.meta[k].unit else k
                                                     for k in keys])
        for row in zip(*columns):
            t = row[0][0]
            stamp = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            writer.writerow([stamp, t] + ["" if p[1] is None else p[1] for p in row])
        return out.getvalue()

    def meta_payload(self) -> dict:
        return {
            "version": VERSION,
            "devices": [{"id": d.id, "title": d.title, "title_de": d.title_de or d.title,
                         "signals": [s.meta(d.id) for s in d.signals]} for d in self.devices],
            "settings": {
                "source": self.settings.source,
                "publish_hz": self.settings.publish_hz,
                "history_minutes": self.settings.history_minutes,
                "history_interval_s": self.settings.history_interval_s,
                "offline_after_s": self.settings.offline_after_s,
                "stale_after_s": self.settings.stale_after_s,
            },
        }
