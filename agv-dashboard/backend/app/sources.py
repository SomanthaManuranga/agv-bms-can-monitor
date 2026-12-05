"""Where CAN frames come from.

  socketcan  - the real bus (can0 on the Raspberry Pi). Reconnects by itself if
               the interface goes down (e.g. "Network is down").
  replay     - a recorded candump log, played back in real time. For development
               at home or on Windows, without any hardware.
  simulate   - synthetic battery that charges and discharges, to test the UI.

All sources only RECEIVE. Nothing is ever sent on the CAN bus.
"""
import asyncio
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import AsyncIterator

from .config import Settings
from .model import Frame

_CANDUMP_LINE = re.compile(r"^\((\d+\.\d+)\)\s+\S+\s+([0-9A-Fa-f]{1,8})#([0-9A-Fa-f]*)\s*$")


def parse_candump_line(line: str):
    """'(1796039441.043394) can0 17F#0000000000006601' -> (ts, can_id, data) or None."""
    m = _CANDUMP_LINE.match(line.strip())
    if not m:
        return None
    try:
        return float(m.group(1)), int(m.group(2), 16), bytes.fromhex(m.group(3))
    except ValueError:
        return None


class Source:
    def __init__(self) -> None:
        self.status = {"mode": "unknown", "state": "starting", "detail": ""}

    def frames(self) -> AsyncIterator[Frame]:
        raise NotImplementedError


class SocketCanSource(Source):
    def __init__(self, channel: str):
        super().__init__()
        self.channel = channel
        self.status = {"mode": "live", "state": "starting", "detail": f"opening {channel}"}
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="can-rx")

    @staticmethod
    def _read_batch(bus) -> list:
        msgs = []
        msg = bus.recv(timeout=0.5)
        while msg is not None:
            msgs.append(msg)
            if len(msgs) >= 500:
                break
            msg = bus.recv(timeout=0)
        return msgs

    async def frames(self) -> AsyncIterator[Frame]:
        import can  # python-can, only needed for the live source

        loop = asyncio.get_running_loop()
        while True:
            bus = None
            try:
                bus = can.Bus(channel=self.channel, interface="socketcan")
                self.status = {"mode": "live", "state": "ok", "detail": self.channel}
                while True:
                    batch = await loop.run_in_executor(self._executor, self._read_batch, bus)
                    for msg in batch:
                        if msg.is_error_frame or msg.is_remote_frame:
                            continue
                        yield Frame(msg.timestamp or time.time(), msg.arbitration_id, bytes(msg.data))
            except asyncio.CancelledError:
                raise
            except Exception as err:  # interface down, missing, permission problem, ...
                self.status = {"mode": "live", "state": "error", "detail": f"{self.channel}: {err}"}
            finally:
                if bus is not None:
                    try:
                        bus.shutdown()
                    except Exception:
                        pass
            await asyncio.sleep(2.0)  # retry


class ReplaySource(Source):
    def __init__(self, path: str, speed: float = 1.0, loop: bool = True):
        super().__init__()
        self.path, self.speed, self.loop = Path(path), max(speed, 0.01), loop
        self.status = {"mode": "replay", "state": "starting", "detail": self.path.name}

    async def frames(self) -> AsyncIterator[Frame]:
        if not self.path.is_file():
            self.status = {"mode": "replay", "state": "error", "detail": f"file not found: {self.path}"}
            while True:
                await asyncio.sleep(3600)
        rounds = 0
        while True:
            rounds += 1
            self.status = {"mode": "replay", "state": "ok",
                           "detail": f"{self.path.name} (x{self.speed:g}, round {rounds})"}
            # Pace against the wall clock (self-correcting, also with coarse
            # Windows timers). Pauses longer than 5 s in the log are shortened.
            prev_ts, log_pos, wall_start = None, 0.0, time.monotonic()
            with self.path.open("r", encoding="ascii", errors="ignore") as fh:
                for line in fh:
                    parsed = parse_candump_line(line)
                    if parsed is None:
                        continue
                    ts, can_id, data = parsed
                    if prev_ts is not None:
                        log_pos += min(max(ts - prev_ts, 0.0), 5.0)
                    prev_ts = ts
                    wait = wall_start + log_pos / self.speed - time.monotonic()
                    if wait > 0.002:
                        await asyncio.sleep(wait)
                    yield Frame(time.time(), can_id, data)
            if not self.loop:
                self.status = {"mode": "replay", "state": "finished", "detail": self.path.name}
                while True:
                    await asyncio.sleep(3600)


def make_source(settings: Settings) -> Source:
    if settings.source == "replay":
        return ReplaySource(settings.replay_file, settings.replay_speed, settings.replay_loop)
    if settings.source == "simulate":
        from .simulator import SimulatedSource
        return SimulatedSource()
    return SocketCanSource(settings.can_channel)
