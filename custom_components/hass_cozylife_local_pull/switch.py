"""Expose CozyLife main switches, individual channels and motor switches."""
from __future__ import annotations

from collections.abc import Callable
import logging
from typing import Any

from homeassistant.components.switch import ENTITY_ID_FORMAT, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from . import register_device_callback
from .const import MOTOR_TYPE_CODE, SWITCH_TYPE_CODE, SWITCH
from .device import CozyLifeDevice, is_switch_bitmap
from .tcp_client import DeviceCommandRejectedError
from .utils import masked_identifier

_LOGGER = logging.getLogger(__name__)
_LOGGER.info('switch')


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add switches for existing and subsequently registered devices."""
    from .motor import CozyLifeMotorSwitch

    def add_device(device: CozyLifeDevice) -> None:
        """Keep the original main switch even when no channels are declared."""
        if SWITCH_TYPE_CODE == device.device_type_code:
            mask = device.switch_mask
            active: list[CozyLifeSwitch] = []
            entities = [CozyLifeSwitch(device, active_switches=active)]
            entities.extend(
                CozyLifeSwitch(device, channel=bit + 1, active_switches=active)
                for bit in range(mask.bit_length())
                if mask & (1 << bit)
            )
        elif (
            MOTOR_TYPE_CODE == device.device_type_code
            and int(SWITCH) in device.dpid
        ):
            entities = [CozyLifeMotorSwitch(device)]
        else:
            return
        hass.loop.call_soon_threadsafe(async_add_entities, entities)

    register_device_callback(entry.runtime_data, add_device)


class CozyLifeSwitch(SwitchEntity):
    _device: CozyLifeDevice
    _attr_is_on = True
    _turn_on_value = 255
    
    def __init__(
        self,
        device: CozyLifeDevice,
        channel: int | None = None,
        *,
        active_switches: list[CozyLifeSwitch] | None = None,
    ) -> None:
        """Keep the registered switch identity for both switches and motors."""
        self._device = device
        self._channel = channel
        self._active_switches = active_switches if active_switches is not None else []
        self._attr_should_poll = channel is None
        self._attr_device_info = device.device_info
        self._switch_value: int | None = None
        self._switch_report_count = 0
        self._attr_available = False
        self._state_updates_active = False
        self._initial_query_complete = False
        self._remove_state_callback: Callable[[], None] | None = None
        self._unique_id = device.device_id
        self._name = device.device_model_name + ' ' + device.device_id[-4:]
        if channel is not None:
            self._unique_id += f"_switch_{channel}"
            self._name += f" Switch {channel}"
        if device.switch_mask:
            # Suggest a stable default only. Home Assistant keeps registered entity IDs.
            self.entity_id = ENTITY_ID_FORMAT.format(slugify(self._unique_id))

    def _apply_switch_value(self, value: int | None) -> None:
        """Keep the last on/off state when the device becomes unavailable."""
        if not is_switch_bitmap(value) and self._device.switch_mask:
            value = None
        self._switch_value = value
        self._attr_available = value is not None
        if value is None:
            return
        if self._channel is None:
            self._attr_is_on = value != 0
        else:
            self._attr_is_on = bool(value & (1 << (self._channel - 1)))

    def _publish_switch_value(self, value: int | None) -> None:
        """Share each reply or connection failure with all enabled switches."""
        for switch in self._active_switches or [self]:
            switch._apply_switch_value(value)
            # Different accepted reports may share the same millisecond timestamp.
            if switch.available:
                switch._switch_report_count += 1
            if switch._initial_query_complete or not switch._state_updates_active:
                switch.async_write_ha_state()

    async def async_update(self) -> None:
        """Query in a worker and apply the result on the event loop."""
        before = self._switch_report_count
        state = await self.hass.async_add_executor_job(self._device.query)
        if not self._state_updates_active:
            return
        # A countdown or an empty reply advances the device timestamp too.
        if SWITCH not in state and self._switch_report_count == before:
            self._publish_switch_value(None)

    def _handle_state_report(
        self, state: dict, sequence_number: int
    ) -> None:
        """Move DPID 1 state from the network thread to the event loop."""
        if SWITCH in state and self.hass is not None:
            self.hass.loop.call_soon_threadsafe(
                self._apply_state_report,
                state[SWITCH],
                sequence_number,
            )

    def _apply_state_report(
        self,
        value: int,
        sequence_number: int,
    ) -> None:
        """Publish one switch state message to Home Assistant."""
        if not self._state_updates_active:
            return
        latest_sequence_number = self._device.last_state_sequence_number
        if (
            latest_sequence_number is not None
            and sequence_number < latest_sequence_number
        ):
            return
        self._publish_switch_value(value)

    async def async_added_to_hass(self) -> None:
        """Subscribe after Home Assistant can safely receive state writes."""
        await super().async_added_to_hass()
        self._state_updates_active = True
        # The main switch is registered first unless disabled in Home Assistant.
        self._attr_should_poll = not self._active_switches
        self._active_switches.append(self)
        if self.should_poll:
            self._remove_state_callback = self._device.add_state_callback(
                self._handle_state_report
            )
            await self.async_update()
        else:
            self._apply_switch_value(self._active_switches[0]._switch_value)
        if self._state_updates_active:
            self._initial_query_complete = True
            _LOGGER.debug(
                'Switch added did=%r channel=%s available=%s',
                masked_identifier(self._device.device_id), self._channel, self.available,
            )

    async def async_will_remove_from_hass(self) -> None:
        """Stop transport callbacks before Home Assistant removes the entity."""
        self._state_updates_active = False
        self._active_switches.remove(self)
        if self._remove_state_callback is not None:
            self._remove_state_callback()
            self._remove_state_callback = None
        await super().async_will_remove_from_hass()

    def update(self) -> None:
        """Poll the device so an unavailable switch can recover."""
        self._apply_switch_value(self._device.query().get(SWITCH))
    
    @property
    def name(self) -> str:
        return self._name
    
    @property
    def available(self) -> bool:
        """Return if the device is available."""
        return self._attr_available
    
    @property
    def is_on(self) -> bool:
        """Return True if entity is on."""
        return self._attr_is_on
    
    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return self._unique_id

    async def _async_control(self, turn_on: bool) -> None:
        """Run device input/output in a worker and own state on the event loop."""
        try:
            if self._channel is None:
                on_value = self._device.switch_mask or self._turn_on_value
                control_succeeded = await self.hass.async_add_executor_job(
                    self._device.control, {SWITCH: on_value if turn_on else 0}
                )
            else:
                before = self._switch_report_count
                control_succeeded = await self.hass.async_add_executor_job(
                    self._device.control_switch_channel, self._channel, turn_on
                )
                if control_succeeded is None:
                    # A newer accepted report may have invalidated the query.
                    if self._switch_report_count == before:
                        self._publish_switch_value(None)
                    raise HomeAssistantError("Unable to read CozyLife switch state")
        except DeviceCommandRejectedError as err:
            raise HomeAssistantError(
                "CozyLife device rejected command"
            ) from err

        if not control_succeeded:
            self._publish_switch_value(None)
            raise HomeAssistantError(
                "Unable to send command to CozyLife device"
            )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on the switch without changing state from a worker thread."""
        _LOGGER.info(f'turn_on:{kwargs}')
        await self._async_control(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the switch without changing state from a worker thread."""
        _LOGGER.info('turn_off')
        await self._async_control(False)
