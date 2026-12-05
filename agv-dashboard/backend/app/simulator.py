"""Synthetic battery for UI testing: drives, idles and charges in a loop.

It produces frames in exactly the same format as the real AGV battery, so the
whole pipeline (decoder -> store -> dashboard) is exercised.
"""
import asyncio
import math
import random
import struct
import time
from typing import AsyncIterator

from .model import Frame
from .sources import Source

NOMINAL_AH = 120
CYCLE_S = 240  # one full drive / idle / charge cycle (accelerated)


def _u16(v: float) -> bytes:
    return struct.pack("<H", max(0, min(0xFFFF, int(round(v)))))


def _s16(v: float) -> bytes:
    return struct.pack("<h", max(-0x8000, min(0x7FFF, int(round(v)))))


class SimulatedSource(Source):
    def __init__(self) -> None:
        super().__init__()
        self.status = {"mode": "simulate", "state": "ok", "detail": ""}
        self.remaining_ah = 70.0
        self.offsets = [random.uniform(-0.004, 0.004) for _ in range(12)]

    def _current(self, t: float) -> float:
        phase = t % CYCLE_S
        if phase < 120:   # driving: varying discharge current
            return -(18 + 10 * math.sin(phase / 6) + random.uniform(-2, 2))
        if phase < 150:   # standing
            return random.uniform(-0.1, 0.05)
        return 25 + random.uniform(-0.5, 0.5)  # charging

    def _frames(self, t: float, dt: float) -> list[tuple[int, bytes]]:
        current = self._current(t)
        self.remaining_ah = min(NOMINAL_AH, max(0.0, self.remaining_ah + current * dt / 3600 * 60))  # x60 faster
        soc = self.remaining_ah / NOMINAL_AH * 100
        ocv = 3.3 + 0.9 * soc / 100
        cells = [ocv + current * 0.0015 + off + random.uniform(-0.0005, 0.0005) for off in self.offsets]
        pack = sum(cells)
        charging = current > 0.3
        temp = 22 + 0.25 * abs(current) + random.uniform(-0.05, 0.05)
        status = 0x100 | (0x001 if charging else 0x002 if current < -0.3 else 0x080)
        fet = 0x01 | 0x02 | 0x10 | (0x08 if charging else 0x04)
        mv = [c * 1000 for c in cells]
        return [
            (0x171, _u16(pack * 1000) + _s16(current / 0.03125) + bytes([fet, 0, 0, 0])),
            (0x172, _u16(status) + bytes([int(soc), 0]) + _u16(self.remaining_ah * 100) + _u16(NOMINAL_AH)),
            (0x176, _u16(pack * 1000) + _u16(pack * 1000 + 5) + _s16(temp * 10) + _s16(21.5 * 10)),
            (0x17C, b"".join(_u16(v) for v in mv[0:4])),
            (0x17D, b"".join(_u16(v) for v in mv[4:8])),
            (0x17E, b"".join(_u16(v) for v in mv[8:12])),
            (0x17F, _u16(0) + _u16(0) + _s16(current * 1000) + _u16(358)),
            (0x100, bytes([0x16]) + b"12S1P\x00\x00"),
            (0x100, bytes([0x15]) + b"SIM0001"),
            (0x100, bytes([0x14, 2, 8, 0, 0, 0, 0, 0])),
            (0x100, bytes([0x09, 3, 4]) + _u16(546) + bytes([0, 0, 0])),
            (0x100, bytes([0x18]) + _u16(380) + _u16(22) + _u16(32407) + b"\x00"),
        ]

    async def frames(self) -> AsyncIterator[Frame]:
        start = last = time.time()
        while True:
            now = time.time()
            for can_id, data in self._frames(now - start, now - last):
                yield Frame(time.time(), can_id, data)
            last = now
            await asyncio.sleep(0.19)
