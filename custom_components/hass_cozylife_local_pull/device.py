"""Represent one ready CozyLife device above its network transport."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from typing import TypeGuard

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN, SWITCH, SWITCH_TYPE_CODE
from .tcp_client import tcp_client
from .utils import Product, switch_preset_value


def registered_devices(registry: dr.DeviceRegistry, entry_id: str) -> dict[str, dr.DeviceEntry]:
    """Resolve identifiers only among devices owned by this config entry."""
    return {
        identifier: device
        for device in dr.async_entries_for_config_entry(registry, entry_id)
        for domain, identifier in device.identifiers
        if domain == DOMAIN
    }


def reported_versions(client: tcp_client) -> dict[str, str]:
    """Omit unreported fields to preserve previously registered versions."""
    return {
        field: value.strip()
        for field in ("sw_version", "hw_version")
        if isinstance(value := getattr(client, field, None), str) and value.strip()
    }


def is_switch_bitmap(value: object) -> TypeGuard[int]:
    """Reject missing values and booleans before applying an eight-bit mask."""
    return type(value) is int and 0 <= value <= 255


class _StateSubscription:
    """Track one entity callback across transport replacement."""

    def __init__(
        self,
        callback: Callable[[dict, int], None],
        remove_callback: Callable[[], None],
    ) -> None:
        self.callback = callback
        self.remove_callback = remove_callback


class CozyLifeDevice:
    """Represent one physical CozyLife device after its handshake completes."""

    def __init__(self, client: tcp_client) -> None:
        """Capture stable identity after the transport handshake has completed."""
        self._client = client
        self._device_id = client.device_id
        # Only the transport changes on reconnect. Entity capabilities stay fixed
        # until a new config entry load rebuilds the device from the catalog.
        self.product: Product = deepcopy(client.product)
        self._state_subscriptions: list[_StateSubscription] = []

    @property
    def device_id(self) -> str:
        """Return the physical device identifier."""
        return self._device_id

    @property
    def device_model_name(self) -> str:
        """Return the localized product name."""
        return self.product[1]['n']

    @property
    def device_type_code(self) -> str:
        """Return the device category reported by product metadata."""
        return self.product[0]

    @property
    def dpid(self) -> list[int]:
        """Return the supported device data point identifiers."""
        return self.product[1]['dpid']

    @property
    def switch_mask(self) -> int:
        """Only a multi-bit product preset declares independent switch channels."""
        if self.device_type_code != SWITCH_TYPE_CODE or int(SWITCH) not in self.dpid:
            return 0
        presets = self.product[1].get("p_c_d") or {}
        value = switch_preset_value(presets.get(SWITCH))
        if value is None or value.bit_count() < 2:
            return 0
        return value

    @property
    def last_state_sequence_number(self) -> int | None:
        """Return the latest accepted device state timestamp."""
        return self._client.last_state_sequence_number

    @property
    def device_info(self) -> DeviceInfo:
        """Return metadata used to group this device's entities."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.device_id)},
            manufacturer="CozyLife",
            model=self.device_model_name,
            name=f"{self.device_model_name} {self.device_id[-4:]}",
            serial_number=self.device_id,
            **reported_versions(self._client),
        )

    def replace_client(self, client: tcp_client) -> tcp_client | None:
        """Switch transport while preserving existing entity subscriptions."""
        previous_client = self._client
        if client is previous_client:
            return None

        for subscription in self._state_subscriptions:
            subscription.remove_callback()
        self._client = client
        for subscription in self._state_subscriptions:
            subscription.remove_callback = client.add_state_callback(
                subscription.callback
            )
        return previous_client

    def query(self, attributes: list[int] | None = None) -> dict:
        """Query device properties through the transport."""
        return self._client.query(attributes)

    def control(self, payload: dict) -> bool:
        """Send a device control request through the transport."""
        return self._client.control(payload)

    def control_switch_channel(self, channel: int, turn_on: bool) -> bool | None:
        """Return None if no safe bitmap was read, otherwise the write result."""
        if not 1 <= channel <= 8:
            return False
        bit = 1 << (channel - 1)
        if not self.switch_mask & bit:
            return False

        current = self.query([int(SWITCH)]).get(SWITCH)
        if not is_switch_bitmap(current):
            return None
        # A channel write replaces the whole bitmap, including other outputs.
        value = current | bit if turn_on else current & ~bit
        return self.control({SWITCH: value})

    def add_state_callback(
        self, callback: Callable[[dict, int], None]
    ) -> Callable[[], None]:
        """Subscribe to validated device state messages."""
        subscription = _StateSubscription(
            callback,
            self._client.add_state_callback(callback),
        )
        self._state_subscriptions.append(subscription)

        def remove_callback() -> None:
            if subscription not in self._state_subscriptions:
                return
            subscription.remove_callback()
            self._state_subscriptions.remove(subscription)

        return remove_callback
