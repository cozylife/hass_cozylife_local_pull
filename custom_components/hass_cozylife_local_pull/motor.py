"""Define motor entities registered through Home Assistant standard platforms."""

from __future__ import annotations

from .const import MOTOR_COUNTDOWN
from .device import CozyLifeDevice
from .number import CozyLifeCountdown
from .switch import CozyLifeSwitch


class CozyLifeMotorSwitch(CozyLifeSwitch):
    """Represent a motor's DPID 1 start and stop control."""

    _turn_on_value = 1

    def __init__(self, device: CozyLifeDevice) -> None:
        """Use a motor-specific unique_id suffix to avoid switch collision."""
        super().__init__(device)
        self._unique_id = f"{device.device_id}_motor_switch"


class CozyLifeMotorCountdown(CozyLifeCountdown):
    """Represent a motor's DPID 6 local countdown."""

    def __init__(self, device: CozyLifeDevice) -> None:
        """Bind the shared countdown behavior to the motor data point."""
        super().__init__(device, MOTOR_COUNTDOWN, "Countdown")
