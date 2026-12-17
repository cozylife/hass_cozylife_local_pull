"""Verify the runtime device boundary shared by CozyLife entities."""

from __future__ import annotations

import asyncio
from importlib.util import find_spec
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.typing import Undefined

import custom_components.hass_cozylife_local_pull as integration
from custom_components.hass_cozylife_local_pull import light as light_platform
from custom_components.hass_cozylife_local_pull import number as number_platform
from custom_components.hass_cozylife_local_pull import switch as switch_platform
from custom_components.hass_cozylife_local_pull.const import DOMAIN
from custom_components.hass_cozylife_local_pull.device import CozyLifeDevice
from custom_components.hass_cozylife_local_pull.light import CozyLifeLight
from custom_components.hass_cozylife_local_pull.motor import (
    CozyLifeMotorCountdown,
    CozyLifeMotorSwitch,
)
from custom_components.hass_cozylife_local_pull.number import CozyLifeCountdown
from custom_components.hass_cozylife_local_pull.switch import CozyLifeSwitch


DEVICE_MODULE = "custom_components.hass_cozylife_local_pull.device"


class RecordingClient:
    """Provide the complete transport surface used by the device object."""

    device_id = "device-1234"
    device_model_name = "Test Socket"
    device_type_code = "00"
    dpid = [1, 2]
    product_presets = {}
    last_state_sequence_number = 1700000000000

    @property
    def product(self):
        """Expose the model returned by the device handshake."""
        return self.device_type_code, {
            "pid": "product-1234", "i": "icon", "n": self.device_model_name,
            "dpid": self.dpid, "p_c_d": self.product_presets,
        }

    def __init__(self) -> None:
        self.query_calls: list[list[int] | None] = []
        self.control_calls: list[dict[str, int]] = []
        self.ready_callbacks = []
        self.state_callbacks = []
        self.closed = False
        self.stop_signaled = False

    def add_ready_callback(self, callback) -> None:
        """Retain a transport callback until the handshake is published."""
        self.ready_callbacks.append(callback)

    def become_ready(self) -> None:
        """Publish the completed handshake to transport subscribers."""
        for callback in tuple(self.ready_callbacks):
            callback(self)

    def query(self, attr: list[int] | None = None) -> dict[str, int]:
        """Record a query and return one device state."""
        self.query_calls.append(attr)
        return {"1": 255}

    def control(self, payload: dict[str, int]) -> bool:
        """Record a control request."""
        self.control_calls.append(payload)
        return True

    def add_state_callback(self, callback):
        """Register a state callback and return its removal callback."""
        self.state_callbacks.append(callback)

        def remove_callback() -> None:
            self.state_callbacks.remove(callback)

        return remove_callback

    def signal_stop(self) -> None:
        """Record the non-blocking shutdown signal."""
        self.stop_signaled = True

    def close(self) -> None:
        """Record transport cleanup."""
        self.closed = True


class SwitchClient(RecordingClient):
    """Deliver switch query results through the same callbacks as the transport."""

    product_presets = {"1": "3"}

    def __init__(self) -> None:
        super().__init__()
        self.state = {"1": 2}

    def report(self, state: dict[str, int], *, advance: bool = True) -> None:
        """Publish one timestamped device reply."""
        if advance:
            self.last_state_sequence_number += 1
        for callback in self.state_callbacks:
            callback(state, self.last_state_sequence_number)

    def query(self, attr: list[int] | None = None) -> dict[str, int]:
        """Return the current physical state separately from the entity cache."""
        self.query_calls.append(attr)
        if self.state:
            self.report(self.state)
        return self.state


class CozyLifeDeviceContractTest(unittest.TestCase):
    """Define the public runtime device contract before implementation."""

    def test_device_class_exists(self) -> None:
        """The integration exposes one device object above the transport."""
        module_spec = find_spec(DEVICE_MODULE)
        self.assertIsNotNone(module_spec)
        if module_spec is None:
            return

        module = __import__(DEVICE_MODULE, fromlist=["CozyLifeDevice"])
        self.assertTrue(hasattr(module, "CozyLifeDevice"))

    def test_device_exposes_identity_and_transport_operations(self) -> None:
        """Entities use the device without reaching into its client."""
        client = RecordingClient()
        device = CozyLifeDevice(client)

        def callback(_state, _sequence_number) -> None:
            pass

        self.assertEqual(device.device_id, "device-1234")
        self.assertEqual(device.device_model_name, "Test Socket")
        self.assertEqual(device.device_type_code, "00")
        self.assertEqual(device.dpid, [1, 2])
        self.assertEqual(device.last_state_sequence_number, 1700000000000)
        self.assertEqual(device.query([2]), {"1": 255})
        self.assertTrue(device.control({"1": 0}))
        remove_callback = device.add_state_callback(callback)

        self.assertEqual(client.query_calls, [[2]])
        self.assertEqual(client.control_calls, [{"1": 0}])
        self.assertEqual(client.state_callbacks, [callback])
        remove_callback()
        self.assertEqual(client.state_callbacks, [])

    def test_product_capabilities_survive_reconnect_and_client_replacement(self) -> None:
        """Only live operations follow the replacement transport."""
        first = RecordingClient()
        first.dpid = [1, 2]
        first.product_presets = {"1": "3"}
        device = CozyLifeDevice(first)
        first.dpid.clear()
        first.product_presets["1"] = "15"
        first.device_model_name = "Revised"
        self.assertEqual(device.dpid, [1, 2])
        self.assertEqual(device.switch_mask, 3)
        self.assertEqual(device.device_model_name, "Test Socket")

        replacement = RecordingClient()
        replacement.device_type_code = "01"
        replacement.device_model_name = "Different"
        replacement.dpid = [1, 4]
        device.replace_client(replacement)
        self.assertEqual(device.device_type_code, "00")
        self.assertEqual(device.device_model_name, "Test Socket")
        self.assertEqual(device.dpid, [1, 2])
        self.assertEqual(device.switch_mask, 3)
        self.assertEqual(device.query([1]), {"1": 255})
        self.assertEqual(replacement.query_calls, [[1]])

    def test_replacing_client_moves_operations_and_state_subscription(self) -> None:
        """Existing entities follow a device when its transport changes."""
        first_client = RecordingClient()
        second_client = RecordingClient()
        device = CozyLifeDevice(first_client)
        received_reports = []

        def callback(state, sequence_number) -> None:
            received_reports.append((state, sequence_number))

        remove_callback = device.add_state_callback(callback)

        replaced_client = device.replace_client(second_client)
        query_result = device.query([2])
        control_result = device.control({"1": 0})
        for state_callback in tuple(second_client.state_callbacks):
            state_callback({"1": 255}, 1700000000001)

        self.assertIs(replaced_client, first_client)
        self.assertEqual(first_client.state_callbacks, [])
        self.assertEqual(first_client.query_calls, [])
        self.assertEqual(first_client.control_calls, [])
        self.assertEqual(second_client.query_calls, [[2]])
        self.assertEqual(second_client.control_calls, [{"1": 0}])
        self.assertEqual(query_result, {"1": 255})
        self.assertTrue(control_result)
        self.assertEqual(
            received_reports,
            [({"1": 255}, 1700000000001)],
        )

        remove_callback()
        self.assertEqual(second_client.state_callbacks, [])
        self.assertIsNone(device.replace_client(second_client))

    def test_device_info_includes_only_reported_versions(self) -> None:
        """Optional handshake fields must not change registry identity."""
        client = RecordingClient()
        client.sw_version, client.hw_version = "1.2.3", "0.0.4"
        device = CozyLifeDevice(client)
        self.assertEqual(device.device_info.sw_version, "1.2.3")
        self.assertEqual(device.device_info.hw_version, "0.0.4")
        self.assertEqual(device.device_info.identifiers, {(DOMAIN, client.device_id)})
        client.sw_version, client.hw_version = 123, " "
        device = CozyLifeDevice(client)
        self.assertIs(device.device_info.sw_version, Undefined)
        self.assertIs(device.device_info.hw_version, Undefined)

    def test_device_info_groups_entities_by_physical_device(self) -> None:
        """The device publishes stable metadata for Home Assistant grouping."""
        device = CozyLifeDevice(RecordingClient())

        self.assertEqual(
            device.device_info.as_dict(),
            {
                "identifiers": {(DOMAIN, "device-1234")},
                "manufacturer": "CozyLife",
                "model": "Test Socket",
                "name": "Test Socket 1234",
                "serial_number": "device-1234",
            },
        )

    def test_ready_client_registers_device_before_notifying_subscribers(self) -> None:
        """One ready transport becomes one registered runtime device."""
        register_device_callback = getattr(
            integration, "register_device_callback", None
        )
        self.assertTrue(callable(register_device_callback))
        if not callable(register_device_callback):
            return

        runtime = {
            "ip": [],
            "known_ips": set(),
            "tcp_client": [],
            "devices": {},
            "device_callbacks": [],
            "lock": threading.RLock(),
            "discovery_lock": threading.RLock(),
            "stopped": False,
        }
        client = RecordingClient()
        notified_devices = []
        register_device_callback(runtime, notified_devices.append)

        with patch.object(integration, "tcp_client", return_value=client):
            integration._add_new_clients(runtime, ["192.0.2.10"])

        self.assertEqual(runtime["devices"], {})
        self.assertEqual(notified_devices, [])

        client.become_ready()
        client.become_ready()

        self.assertEqual(list(runtime["devices"]), ["device-1234"])
        self.assertEqual(notified_devices, [runtime["devices"]["device-1234"]])
        self.assertIsInstance(notified_devices[0], CozyLifeDevice)
        self.assertFalse(client.closed)
        self.assertEqual(runtime["tcp_client"], [client])

    def test_all_entity_variants_belong_to_the_runtime_device(self) -> None:
        """Keep existing registry identities and group entities by physical device."""
        device = CozyLifeDevice(RecordingClient())
        entities = (
            CozyLifeLight(device),
            CozyLifeSwitch(device),
            CozyLifeCountdown(device, "2", "Countdown 1"),
            CozyLifeMotorSwitch(device),
            CozyLifeMotorCountdown(device),
        )
        expected_identities = (
            ("device-1234", "Test Socket 1234"),
            ("device-1234", "Test Socket 1234"),
            ("device-1234_countdown_1", "Test Socket 1234 Countdown 1"),
            ("device-1234", "Test Socket 1234"),
            ("device-1234_countdown", "Test Socket 1234 Countdown"),
        )

        for entity, (unique_id, name) in zip(
            entities, expected_identities, strict=True
        ):
            with self.subTest(entity=type(entity).__name__):
                self.assertEqual(entity.device_info, device.device_info)
                self.assertEqual(entity.unique_id, unique_id)
                self.assertEqual(entity.name, name)


class DevicePlatformSetupTest(unittest.IsolatedAsyncioTestCase):
    """Verify platforms consume registered devices rather than transports."""

    async def test_switch_entities_follow_only_valid_preset_bits(self) -> None:
        """Preserve the main switch and add only the declared physical channels."""
        cases = (
            ({"1": "3"}, [1, 2]),
            ({"1": "15"}, [1, 2, 3, 4]),
            ({"1": 129}, [1, 8]),
            ({"1": "255"}, list(range(1, 9))),
            ({}, []),
            ({"1": "1"}, []),
            ({"1": "4"}, []),
            ({"1": "0"}, []),
            ({"1": "-1"}, []),
            ({"1": "259"}, []),
            ({"1": "invalid"}, []),
            ({"1": 3.5}, []),
        )
        for presets, channels in cases:
            with self.subTest(presets=presets):
                client = RecordingClient()
                client.device_id = "abcd1234"
                client.product_presets = presets
                device = CozyLifeDevice(client)
                entities = await self.add_switches(device)
                unique_ids = ["abcd1234"] + [f"abcd1234_switch_{n}" for n in channels]
                self.assertEqual(
                    [entity.unique_id for entity in entities],
                    unique_ids,
                )
                self.assertEqual(
                    [entity.entity_id for entity in entities],
                    [f"switch.{uid}" for uid in unique_ids] if channels else [None],
                )
                self.assertEqual(entities[0].name, "Test Socket 1234")
                self.assertEqual(len({e.name for e in entities}), len(entities))
                self.assertTrue(
                    all(e.device_info == device.device_info for e in entities)
                )
                self.assertEqual(client.query_calls, [])

    async def add_switches(self, device: CozyLifeDevice) -> list[CozyLifeSwitch]:
        """Register a ready device through the Home Assistant switch platform."""
        runtime = {
            "devices": {device.device_id: device},
            "device_callbacks": [],
            "lock": threading.RLock(),
            "stopped": False,
        }
        entities = []
        await switch_platform.async_setup_entry(
            SimpleNamespace(loop=asyncio.get_running_loop()),
            SimpleNamespace(runtime_data=runtime),
            entities.extend,
        )
        await asyncio.sleep(0)
        return entities

    async def start_switches(self, client: SwitchClient) -> list[CozyLifeSwitch]:
        """Let each query callback run before the next entity joins."""
        async def run_job(target, *args):
            result = await asyncio.to_thread(target, *args)
            await asyncio.sleep(0)
            return result

        entities = await self.add_switches(CozyLifeDevice(client))
        for entity in entities:
            entity.hass = SimpleNamespace(
                loop=asyncio.get_running_loop(), async_add_executor_job=run_job
            )
            entity.async_write_ha_state = Mock()
            await entity.async_added_to_hass()
            await asyncio.sleep(0)
        return entities

    async def test_switches_share_one_query_and_follow_each_report(self) -> None:
        """A late channel uses the latest reply and never polls independently."""
        client = SwitchClient()
        main, first, second = await self.start_switches(client)
        self.assertEqual(client.query_calls, [None])
        self.assertTrue(main.should_poll)
        self.assertFalse(first.should_poll)
        self.assertFalse(second.should_poll)
        self.assertTrue(all(e.available for e in (main, first, second)))
        self.assertEqual((main.is_on, first.is_on, second.is_on), (True, False, True))

        client.report({"1": 1})
        await asyncio.sleep(0)
        self.assertEqual((main.is_on, first.is_on, second.is_on), (True, True, False))
        client.report({"1": 0})
        await asyncio.sleep(0)
        self.assertEqual((main.is_on, first.is_on, second.is_on), (False, False, False))

        # A queued switch report can be superseded before the event loop runs it.
        client.report({"1": 3})
        client.report({"2": 42})
        await asyncio.sleep(0)
        self.assertEqual((main.is_on, first.is_on, second.is_on), (False, False, False))

    async def test_channel_control_reads_each_time_and_preserves_other_bits(self) -> None:
        """Sending a command alone cannot replace the last reported state."""
        client = SwitchClient()
        main, first, second = await self.start_switches(client)
        await first.async_turn_on()
        await asyncio.sleep(0)
        self.assertEqual(client.control_calls, [{"1": 3}])
        self.assertFalse(first.is_on)
        self.assertTrue(second.is_on)

        client.state = {"1": 3}
        await first.async_turn_off()
        client.state = {"1": 2}
        await second.async_turn_off()
        self.assertEqual(client.query_calls, [None, [1], [1], [1]])
        self.assertEqual(client.control_calls, [{"1": 3}, {"1": 2}, {"1": 0}])

        await main.async_turn_on()
        await main.async_turn_off()
        self.assertEqual(client.control_calls[-2:], [{"1": 3}, {"1": 0}])
        self.assertEqual(len(client.query_calls), 4)

    async def test_failed_channel_read_never_sends_and_all_switches_recover(self) -> None:
        """A missing or invalid bitmap cannot be treated as all channels off."""
        client = SwitchClient()
        switches = await self.start_switches(client)
        for state in ({}, {"2": 0}, {"1": None}, {"1": True}, {"1": -1}, {"1": 256}):
            with self.subTest(state=state):
                client.state = state
                with self.assertRaises(HomeAssistantError):
                    await switches[1].async_turn_on()
                await asyncio.sleep(0)
                self.assertEqual(client.control_calls, [])
                self.assertFalse(any(s.available for s in switches))
                self.assertEqual([s.is_on for s in switches], [True, False, True])
                client.report({"1": 2})
                await asyncio.sleep(0)
                self.assertTrue(all(s.available for s in switches))

    async def test_failed_main_poll_affects_every_channel_until_next_reply(self) -> None:
        """An empty device query must not leave channels showing stale availability."""
        client = SwitchClient()
        switches = await self.start_switches(client)
        for state in ({}, {"2": 12}):
            with self.subTest(state=state):
                client.state = state
                await switches[0].async_update()
                await asyncio.sleep(0)
                self.assertFalse(any(s.available for s in switches))
                client.report({"1": 0})
                await asyncio.sleep(0)
                self.assertTrue(all(s.available for s in switches))
                self.assertFalse(any(s.is_on for s in switches))

    async def test_poll_uses_accepted_switch_report_when_query_lacks_switch(self) -> None:
        """Equal timestamps can merge a switch report with a countdown reply."""
        client = SwitchClient()
        switches = await self.start_switches(client)

        def merged_reply(_attributes):
            client.report({"1": 1, "2": 12})
            return {"2": 12}

        with patch.object(client, "query", side_effect=merged_reply):
            await switches[0].async_update()
            await asyncio.sleep(0)
        self.assertTrue(all(s.available for s in switches))
        self.assertEqual([s.is_on for s in switches], [True, True, False])

        def empty_reply(_attributes):
            client.report({})
            return {}

        with patch.object(client, "query", side_effect=empty_reply):
            await switches[0].async_update()
            await asyncio.sleep(0)
        self.assertFalse(any(s.available for s in switches))

    async def test_superseded_channel_read_keeps_newer_switch_report(self) -> None:
        """The transport returns no data for a stale query, even if a report arrived."""
        client = SwitchClient()
        switches = await self.start_switches(client)

        def superseded_query(_attributes):
            client.report({"1": 1})
            return {}

        with patch.object(client, "query", side_effect=superseded_query):
            with self.assertRaises(HomeAssistantError):
                await switches[1].async_turn_off()
        self.assertEqual(client.control_calls, [])
        self.assertTrue(all(s.available for s in switches))
        self.assertEqual([s.is_on for s in switches], [True, True, False])

    async def test_equal_timestamp_report_survives_failed_poll_and_channel_read(self) -> None:
        """An accepted report may reuse the last Unix millisecond timestamp."""
        client = SwitchClient()
        switches = await self.start_switches(client)

        def rejected_query(_attributes):
            client.report({"1": 1}, advance=False)
            return {}

        with patch.object(client, "query", side_effect=rejected_query):
            await switches[0].async_update()
            self.assertTrue(all(s.available for s in switches))
            with self.assertRaises(HomeAssistantError):
                await switches[1].async_turn_off()
        self.assertTrue(all(s.available for s in switches))
        self.assertEqual([s.is_on for s in switches], [True, True, False])
        self.assertEqual(client.control_calls, [])

    async def test_light_platform_adds_registered_device_without_querying(self) -> None:
        """Config entry setup adds a device-backed light without blocking I/O."""
        setup_entry = getattr(light_platform, "async_setup_entry", None)
        self.assertTrue(callable(setup_entry))
        if not callable(setup_entry):
            return

        client = RecordingClient()
        client.device_type_code = "01"
        client.dpid = [1, 4]
        device = CozyLifeDevice(client)
        runtime = {
            "devices": {device.device_id: device},
            "device_callbacks": [],
            "lock": threading.RLock(),
            "stopped": False,
        }
        entry = SimpleNamespace(runtime_data=runtime)
        added_entities = []
        hass = SimpleNamespace(loop=asyncio.get_running_loop())

        await setup_entry(hass, entry, added_entities.extend)
        await asyncio.sleep(0)

        self.assertEqual(len(added_entities), 1)
        self.assertIsInstance(added_entities[0], CozyLifeLight)
        self.assertEqual(added_entities[0].device_info, device.device_info)
        self.assertEqual(client.query_calls, [])

    async def test_switch_platform_adds_registered_device_without_querying(self) -> None:
        """Config entry setup adds a device-backed switch without blocking I/O."""
        client = RecordingClient()
        device = CozyLifeDevice(client)
        added_entities = await self.add_switches(device)

        self.assertEqual(len(added_entities), 1)
        self.assertIsInstance(added_entities[0], CozyLifeSwitch)
        self.assertEqual(added_entities[0].device_info, device.device_info)
        self.assertEqual(client.query_calls, [])

    async def test_number_platform_adds_registered_countdown(self) -> None:
        """Config entry setup adds countdown entities from device capabilities."""
        setup_entry = getattr(number_platform, "async_setup_entry", None)
        self.assertTrue(callable(setup_entry))
        if not callable(setup_entry):
            return

        client = RecordingClient()
        device = CozyLifeDevice(client)
        runtime = {
            "devices": {device.device_id: device},
            "device_callbacks": [],
            "lock": threading.RLock(),
            "stopped": False,
        }
        entry = SimpleNamespace(runtime_data=runtime)
        added_entities = []
        hass = SimpleNamespace(loop=asyncio.get_running_loop())

        await setup_entry(hass, entry, added_entities.extend)
        await asyncio.sleep(0)

        self.assertEqual(len(added_entities), 1)
        self.assertIsInstance(added_entities[0], CozyLifeCountdown)
        self.assertEqual(added_entities[0]._dp_id, "2")
        self.assertEqual(added_entities[0].device_info, device.device_info)
        self.assertEqual(client.query_calls, [])
