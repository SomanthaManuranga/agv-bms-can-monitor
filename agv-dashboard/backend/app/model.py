"""Shared data types."""
from dataclasses import asdict, dataclass
from typing import Optional


@dataclass(frozen=True)
class Frame:
    """One CAN frame. ts = wall-clock time in seconds (Unix epoch)."""
    ts: float
    can_id: int
    data: bytes


@dataclass(frozen=True)
class Signal:
    """Description of one value a device provides (used by API, alarms and dashboard).

    kind:
      "number"  numeric value (uses unit, precision and the limits)
      "bool"    on / off
      "text"    free text (serial number, version, ...)
      "enum"    one language-neutral code, e.g. "charging" (the dashboard translates it)
      "flags"   several codes separated by commas, e.g. "idle_charge,power_on"
    """
    key: str                      # short key inside the device, e.g. "pack_voltage"
    label: str                    # English name
    unit: str = ""
    group: str = "general"        # used by the dashboard to group values
    kind: str = "number"
    precision: int = 2            # decimals shown in the dashboard
    history: bool = False         # keep a trend history for charts
    warn_low: Optional[float] = None
    warn_high: Optional[float] = None
    alarm_low: Optional[float] = None
    alarm_high: Optional[float] = None
    description: str = ""
    label_de: str = ""            # German name (falls back to label)

    def meta(self, device_id: str) -> dict:
        data = asdict(self)
        data["key"] = f"{device_id}.{self.key}"
        data["device"] = device_id
        return data

    def check(self, value) -> Optional[tuple[str, str, float]]:
        """Compare a value with the limits.

        Returns (level, direction, limit), e.g. ("alarm", "low", 3.0), or None if fine.
        """
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return None
        if self.alarm_low is not None and value < self.alarm_low:
            return "alarm", "low", self.alarm_low
        if self.alarm_high is not None and value > self.alarm_high:
            return "alarm", "high", self.alarm_high
        if self.warn_low is not None and value < self.warn_low:
            return "warning", "low", self.warn_low
        if self.warn_high is not None and value > self.warn_high:
            return "warning", "high", self.warn_high
        return None
