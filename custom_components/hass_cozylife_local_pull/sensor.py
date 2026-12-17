"""Expose the electrical measurements declared by each CozyLife product."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import register_device_callback
from .const import SWITCH_TYPE_CODE
from .device import CozyLifeDevice

METERS = {
    27: SensorEntityDescription(
        key="current",
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.MILLIAMPERE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    28: SensorEntityDescription(
        key="power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    29: SensorEntityDescription(
        key="voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    42: SensorEntityDescription(
        key="energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Register only the metering capabilities advertised by electrical devices."""

    def add_device(device: CozyLifeDevice) -> None:
        if device.device_type_code != SWITCH_TYPE_CODE:
            return
        meters: list[CozyLifeMeter] = []
        for key, description in METERS.items():
            if key in device.dpid:
                meters.append(CozyLifeMeter(device, key, description, meters))
        if meters:
            hass.loop.call_soon_threadsafe(async_add_entities, meters)

    register_device_callback(entry.runtime_data, add_device)


class CozyLifeMeter(SensorEntity):
    """Share one explicit attribute query among a device's enabled sensors."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_available = False

    def __init__(
        self,
        device: CozyLifeDevice,
        key: int,
        description: SensorEntityDescription,
        meters: list[CozyLifeMeter],
    ) -> None:
        self._device = device
        self._key = key
        self._meters = meters
        self._added = False
        self._report_count = 0
        self.entity_description = description
        self._attr_unique_id = f"{device.device_id}_{description.key}"
        self._attr_device_info = device.device_info

    async def async_added_to_hass(self) -> None:
        """Let the first enabled entity subscribe and poll even if others are disabled."""
        await super().async_added_to_hass()
        self._attr_should_poll = not any(m.should_poll for m in self._meters)
        if self.should_poll:
            self.async_on_remove(self._device.add_state_callback(self._handle_report))
            await self.async_update()
        self._added = True

    async def async_update(self) -> None:
        """The generic switch query can omit current and voltage on metered plugs."""
        before = {m._key: m._report_count for m in self._meters}
        state = await self.hass.async_add_executor_job(self._device.query, list(before))
        # Valid replies arrive through the same callback as unsolicited reports.
        for meter in self._meters:
            if (
                str(meter._key) not in state
                and before[meter._key] == meter._report_count
            ):
                meter._set_reading(None)

    def _handle_report(self, state: dict, sequence_number: int) -> None:
        """Move network callbacks to the Home Assistant event loop."""
        self.hass.loop.call_soon_threadsafe(self._apply_report, state, sequence_number)

    def _apply_report(self, state: dict, sequence_number: int) -> None:
        """Accept partial reports without erasing unrelated measurements."""
        latest = self._device.last_state_sequence_number
        if latest is not None and sequence_number < latest:
            return
        for meter in self._meters:
            key = str(meter._key)
            if key in state:
                meter._report_count += 1
                meter._set_reading(state[key])

    def _set_reading(self, raw: object) -> None:
        """Only cumulative energy has a scale factor of one thousand."""
        self._attr_available = type(raw) is int and raw >= 0
        if self._attr_available:
            self._attr_native_value = raw / 1000 if self._key == 42 else raw
        if self._added:
            self.async_write_ha_state()
