"""Optional long-term recorder: stores every raw CAN frame in candump format.

One file per hour (can_YYYY-MM-DD_HH.log). Files older than keep_days are deleted.
The files can be replayed later with AGV_SOURCE=replay or with `canplayer`.

Safety:
  * recording pauses when the disk has less than min_free_mb free space, so the
    SD card of the Pi can never fill up and stop the whole computer
  * a write error (card removed, no permission) does not disturb the dashboard:
    the recorder reports the problem and tries again after one minute
"""
import shutil
import time
from pathlib import Path
from typing import Optional, TextIO

from .model import Frame

RETRY_S = 60.0
DISK_CHECK_S = 30.0


class Recorder:
    def __init__(self, directory: str, channel: str, keep_days: int, min_free_mb: int = 1000):
        self.dir = Path(directory)
        self.channel = channel
        self.keep_days = keep_days
        self.min_free_mb = min_free_mb
        self.status = {"state": "starting", "detail": str(self.dir), "file": ""}
        self._file: Optional[TextIO] = None
        self._name = ""
        self._last_flush = 0.0
        self._last_cleanup = 0.0
        self._last_disk_check = 0.0
        self._paused_until = 0.0

    def _disk_ok(self, now: float) -> bool:
        if now - self._last_disk_check < DISK_CHECK_S:
            return self.status["state"] != "low_disk"
        self._last_disk_check = now
        free_mb = shutil.disk_usage(self.dir).free / 1_000_000
        if free_mb < self.min_free_mb:
            self._close_file()
            self.status = {"state": "low_disk", "file": "",
                           "detail": f"only {free_mb:.0f} MB free (limit {self.min_free_mb} MB)"}
            return False
        return True

    def write(self, frame: Frame) -> None:
        now = time.monotonic()
        if now < self._paused_until:
            return
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            if not self._disk_ok(now):
                return
            name = time.strftime("can_%Y-%m-%d_%H.log", time.localtime(frame.ts))
            if name != self._name or self._file is None:
                self._close_file()
                self._file = (self.dir / name).open("a", encoding="ascii")
                self._name = name
                self.status = {"state": "recording", "file": name, "detail": str(self.dir)}
            self._file.write(f"({frame.ts:.6f}) {self.channel} {frame.can_id:03X}#{frame.data.hex().upper()}\n")
            if now - self._last_flush > 2:
                self._file.flush()
                self._last_flush = now
            if now - self._last_cleanup > 3600:
                self._last_cleanup = now
                self._cleanup()
        except OSError as err:
            self._close_file()
            self._paused_until = now + RETRY_S
            self.status = {"state": "error", "file": "", "detail": str(err)}

    def _cleanup(self) -> None:
        limit = time.time() - self.keep_days * 86400
        for path in self.dir.glob("can_*.log"):
            try:
                if path.stat().st_mtime < limit:
                    path.unlink()
            except OSError:
                pass

    def _close_file(self) -> None:
        if self._file:
            try:
                self._file.close()
            except OSError:
                pass
        self._file = None
        self._name = ""

    def close(self) -> None:
        self._close_file()
