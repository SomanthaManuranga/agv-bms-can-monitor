"""All settings come from environment variables, so Docker / systemd can change them.

Wrong values (text instead of a number, zero, negative) never crash the server:
the default is used and a warning is logged.
"""
import logging
import os
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("agv")
_DEFAULT_FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _num(name: str, default: float, low: float, high: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except ValueError:
        log.warning("%s=%r is not a number - using %s", name, raw, default)
        return default
    if not low <= value <= high:
        log.warning("%s=%s is outside %s..%s - using %s", name, raw, low, high, default)
        return default
    return value


@dataclass(frozen=True)
class Settings:
    source: str               # "socketcan" (real bus), "replay" (recorded log) or "simulate"
    can_channel: str          # e.g. "can0"
    replay_file: str          # candump log file used by the replay source
    replay_speed: float       # 1.0 = real time, 10.0 = ten times faster
    replay_loop: bool         # start again at the end of the file
    publish_hz: float         # how often the browser gets a new snapshot
    history_minutes: int      # how much trend history the server keeps in memory
    history_interval_s: float # one history point every N seconds
    offline_after_s: float    # device counts as offline after this many seconds of silence
    stale_after_s: float      # a single value counts as outdated after this many seconds
    alarm_hold_s: float       # an alarm stays visible this long after it cleared (no flicker)
    max_clients: int          # maximum number of browsers connected at the same time
    record_dir: str           # if set (and source = socketcan): store raw CAN frames here
    record_keep_days: int     # delete recordings older than this
    record_min_free_mb: int   # pause recording when the disk has less free space than this
    frontend_dir: str
    host: str
    port: int


def load_settings() -> Settings:
    source = _env("AGV_SOURCE", "socketcan").strip().lower()
    if source not in ("socketcan", "replay", "simulate"):
        log.warning("AGV_SOURCE=%r is unknown - using socketcan", source)
        source = "socketcan"
    return Settings(
        source=source,
        can_channel=_env("AGV_CAN_CHANNEL", "can0"),
        replay_file=_env("AGV_REPLAY_FILE", ""),
        replay_speed=_num("AGV_REPLAY_SPEED", 1.0, 0.01, 1000),
        replay_loop=_env("AGV_REPLAY_LOOP", "1") == "1",
        publish_hz=_num("AGV_PUBLISH_HZ", 2, 0.2, 20),
        history_minutes=int(_num("AGV_HISTORY_MINUTES", 60, 1, 24 * 60)),
        history_interval_s=_num("AGV_HISTORY_INTERVAL_S", 1, 0.2, 60),
        offline_after_s=_num("AGV_OFFLINE_AFTER_S", 3, 0.5, 600),
        stale_after_s=_num("AGV_STALE_AFTER_S", 10, 1, 3600),
        alarm_hold_s=_num("AGV_ALARM_HOLD_S", 5, 0, 600),
        max_clients=int(_num("AGV_MAX_CLIENTS", 30, 1, 1000)),
        record_dir=_env("AGV_RECORD_DIR", ""),
        record_keep_days=int(_num("AGV_RECORD_KEEP_DAYS", 14, 1, 3650)),
        record_min_free_mb=int(_num("AGV_RECORD_MIN_FREE_MB", 1000, 0, 10_000_000)),
        frontend_dir=_env("AGV_FRONTEND_DIR", str(_DEFAULT_FRONTEND)),
        host=_env("AGV_HOST", "0.0.0.0"),
        port=int(_num("AGV_PORT", 8080, 1, 65535)),
    )
