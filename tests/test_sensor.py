"""Check electrical meter registration, batching and device reports."""

import asyncio
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import Mock

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass

from custom_components.hass_cozylife_local_pull import sensor
from custom_components.hass_cozylife_local_pull.const import DOMAIN
from custom_components.hass_cozylife_local_pull.device import CozyLifeDevice


class MeterTest(unittest.IsolatedAsyncioTestCase):
    """Run the sensor platform against a transport that dispatches query replies."""

    async def setup_meters(self, dpids, category="00"):
        self.client = Mock(
            device_id="meter-1234",
            product=(category, {"n": "Outlet", "dpid": dpids}),
            last_state_sequence_number=1000,
        )
        self.hass = SimpleNamespace(
            loop=asyncio.get_running_loop(), async_add_executor_job=asyncio.to_thread
        )
        device = CozyLifeDevice(self.client)
        entry = SimpleNamespace(
            runtime_data={
                "devices": {device.device_id: device},
                "device_callbacks": [],
                "lock": threading.RLock(),
                "stopped": False,
            }
        )
        meters = []
        await sensor.async_setup_entry(self.hass, entry, meters.extend)
        await asyncio.sleep(0)
        for meter in meters:
            meter.hass = self.hass
            meter.async_write_ha_state = Mock()
        return meters

    async def test_only_declared_electrical_meters(self):
        """Neither a countdown nor daily consumption represents total energy."""
        self.assertEqual(await self.setup_meters([1, 2, 26]), [])
        self.assertEqual(await self.setup_meters([27, 28, 29, 42], "01"), [])
        meters = await self.setup_meters([28, 42])
        self.assertEqual(
            [m.unique_id for m in meters], ["meter-1234_power", "meter-1234_energy"]
        )
        for meter in meters:
            self.assertEqual(meter.device_info.identifiers, {(DOMAIN, "meter-1234")})

    def reply(self, state):
        """Simulate the network thread delivering a validated response before return."""

        def query(_attributes):
            if state:
                self.client.add_state_callback.call_args.args[0](state, 1000)
            return state

        self.client.query.side_effect = query

    async def test_one_batch_updates_units_and_statistics(self):
        meters = await self.setup_meters([1, 2, 26, 27, 28, 29, 42])
        self.reply({"27": 62, "28": 4, "29": 231, "42": 18})
        await asyncio.gather(*(m.async_added_to_hass() for m in meters))
        await asyncio.sleep(0)
        self.client.query.assert_called_once_with([27, 28, 29, 42])
        self.assertEqual([m.should_poll for m in meters], [True, False, False, False])
        self.assertEqual([m.native_value for m in meters], [62, 4, 231, 0.018])
        self.assertEqual(
            [m.native_unit_of_measurement for m in meters], ["mA", "W", "V", "kWh"]
        )
        self.assertEqual(
            [m.device_class for m in meters],
            [
                SensorDeviceClass.CURRENT,
                SensorDeviceClass.POWER,
                SensorDeviceClass.VOLTAGE,
                SensorDeviceClass.ENERGY,
            ],
        )
        self.assertEqual(
            [m.state_class for m in meters],
            [
                *([SensorStateClass.MEASUREMENT] * 3),
                SensorStateClass.TOTAL_INCREASING,
            ],
        )
        self.assertTrue(all(m.available for m in meters))

    async def test_disabled_first_meter_partial_push_failure_and_recovery(self):
        _, power, energy = await self.setup_meters([27, 28, 42])
        self.reply({"28": 0, "42": 1234})
        await power.async_added_to_hass()
        await energy.async_added_to_hass()
        await asyncio.sleep(0)
        self.assertTrue(power.should_poll)
        self.assertEqual((power.native_value, energy.native_value), (0, 1.234))
        report = self.client.add_state_callback.call_args.args[0]
        report({"28": 3}, 1000)
        report({"28": 20, "42": 10}, 999)
        await asyncio.sleep(0)
        self.assertEqual((power.native_value, energy.native_value), (3, 1.234))
        self.reply({})
        await power.async_update()
        await asyncio.sleep(0)
        self.assertFalse(power.available)
        self.assertFalse(energy.available)
        self.assertNotEqual(energy.native_value, 0)
        self.reply({"28": 5})
        await power.async_update()
        await asyncio.sleep(0)
        self.assertEqual(power.native_value, 5)
        self.assertTrue(power.available)
        self.assertFalse(energy.available)
        report({"42": 0, "28": True}, 1000)
        await asyncio.sleep(0)
        self.assertEqual(energy.native_value, 0)
        self.assertTrue(energy.available)
        self.assertFalse(power.available)
        power._call_on_remove_callbacks()
        self.client.add_state_callback.return_value.assert_called_once_with()
