"""Verify that discovery diagnostics report registration without private data."""

import json
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import patch

from custom_components.hass_cozylife_local_pull import diagnostics
from custom_components.hass_cozylife_local_pull.const import DOMAIN


class DiscoveryDiagnosticsTest(unittest.IsolatedAsyncioTestCase):
    """Exercise the downloadable diagnostics with failed and ready clients."""

    async def test_diagnostics_match_registration_and_hide_identifiers(self):
        ready = SimpleNamespace(
            device_id="secret-device-1234", connection_stage="ready"
        )
        failed = SimpleNamespace(device_id="", connection_stage="handshake_failed")
        runtime = {
            "lock": threading.RLock(),
            "auto_discovery": True,
            "discovered_ips": {"192.0.2.10"},
            "ip": ["192.0.2.10", "192.0.2.20"],
            "tcp_client": [ready, failed],
        }
        entry = SimpleNamespace(
            runtime_data=runtime,
            data={"ip": ["192.0.2.20"], "token": "sample-credential"},
            entry_id="entry",
        )
        entities = [
            SimpleNamespace(device_id=key) for key in ("reg-id", "reg-id", "other")
        ]
        with (
            patch("homeassistant.helpers.device_registry.async_get"),
            patch(
                "homeassistant.helpers.device_registry.async_entries_for_config_entry"
            ) as devices,
            patch.object(diagnostics.er, "async_get"),
            patch.object(
                diagnostics.er, "async_entries_for_config_entry", return_value=entities
            ),
        ):
            devices.return_value = [
                SimpleNamespace(id="reg-id", identifiers={(DOMAIN, ready.device_id)})
            ]
            data = await diagnostics.async_get_config_entry_diagnostics(None, entry)
            first, second = data["targets"]
            self.assertTrue(first["discovery_reply"])
            self.assertFalse(first["configured"])
            self.assertEqual(first["registered_entities"], 2)
            self.assertFalse(second["discovery_reply"])
            self.assertTrue(second["configured"])
            self.assertEqual(second["connection_stage"], "handshake_failed")
            self.assertEqual(second["registered_entities"], 0)
            for secret in ("192.0.2.", "secret-device", "sample-credential", "reg-id"):
                self.assertNotIn(secret, json.dumps(data))

            runtime.update(auto_discovery=False, discovered_ips=set())
            data = await diagnostics.async_get_config_entry_diagnostics(None, entry)
            self.assertIsNone(data["targets"][1]["discovery_reply"])

    async def test_entry_without_runtime_data(self):
        result = await diagnostics.async_get_config_entry_diagnostics(
            None, SimpleNamespace()
        )
        self.assertEqual(result, {"runtime_available": False})
