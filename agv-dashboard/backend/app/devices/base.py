"""Base class for every device on the AGV CAN bus.

To add a new device later (motor controller, IMU, charger, ...):
  1. create devices/<name>.py with a class derived from Device
  2. list its signals (with English + German labels) and write decode()
  3. register it in devices/__init__.py
The API, history, alarms, stale-data detection and the "All signals" table
pick it up automatically.
"""
from abc import ABC, abstractmethod
from typing import Any

from ..model import Signal


class Device(ABC):
    id: str = "device"         # short id, used as key prefix ("bms.soc")
    title: str = "Device"      # English name
    title_de: str = ""         # German name (falls back to title)
    signals: list[Signal] = []

    @abstractmethod
    def accepts(self, can_id: int) -> bool:
        """True if this device understands the CAN id."""

    @abstractmethod
    def decode(self, can_id: int, data: bytes) -> dict[str, Any]:
        """Turn one frame into {short_key: value}. Return {} if nothing useful."""

    def derive(self, values: dict[str, Any]) -> dict[str, Any]:
        """Optional computed values (power, min/max, ...).

        `values` only contains FRESH decoded values - anything that stopped
        updating is left out, so computed values never use outdated inputs.
        """
        return {}
