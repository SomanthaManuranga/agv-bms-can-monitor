"""Device registry - add new CAN devices here."""
from .base import Device
from .bms import BmsDevice


def load_devices() -> list[Device]:
    return [
        BmsDevice(),
        # MotorControllerDevice(),   <- future devices go here
    ]
