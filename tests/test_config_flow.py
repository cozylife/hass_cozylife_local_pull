"""Verify YAML import into the CozyLife Home Assistant config entry."""

from __future__ import annotations

from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, patch

from homeassistant import loader
from homeassistant.config_entries import (
    ConfigEntries,
    SOURCE_IMPORT,
    SOURCE_RECONFIGURE,
    SOURCE_USER,
)
from homeassistant.core import HomeAssistant
from homeassistant.loader import DATA_COMPONENTS

import custom_components.hass_cozylife_local_pull.config_flow as config_flow_module
from custom_components.hass_cozylife_local_pull import async_setup
from custom_components.hass_cozylife_local_pull.const import DOMAIN


CONFIG_FLOW_MODULE = "custom_components.hass_cozylife_local_pull.config_flow"
STRINGS_PATH = (
    Path(__file__).parents[1]
    / "custom_components"
    / "hass_cozylife_local_pull"
    / "strings.json"
)


class ConfigFlowContractTest(unittest.TestCase):
    """Define the integration's config flow contract."""

    def test_config_flow_class_exists(self) -> None:
        """The integration exposes a Home Assistant config flow handler."""
        module_spec = find_spec(CONFIG_FLOW_MODULE)
        self.assertIsNotNone(module_spec)
        if module_spec is None:
            return

        module = __import__(CONFIG_FLOW_MODULE, fromlist=["CozyLifeConfigFlow"])
        self.assertTrue(hasattr(module, "CozyLifeConfigFlow"))

    def test_form_translations_cover_add_edit_and_validation(self) -> None:
        """Both forms share labels and explain the file configuration lock."""
        for path in (
            STRINGS_PATH,
            *(STRINGS_PATH.parent / "translations").glob("*.json"),
        ):
            config = json.loads(path.read_text(encoding="utf-8"))["config"]
            for step in ("user", "reconfigure"):
                self.assertEqual(
                    set(config["step"][step]["data"]), {"lang", "ip", "auto_discovery"}
                )
            self.assertIn("configuration.yaml", config["abort"]["yaml_managed"])


class ConfigFlowBehaviorTest(unittest.IsolatedAsyncioTestCase):
    """Verify file and user input share a single config entry."""

    async def asyncSetUp(self) -> None:
        """Create a real Home Assistant config flow manager without disk writes."""
        self.config_dir = TemporaryDirectory()
        self.addCleanup(self.config_dir.cleanup)
        self.hass = HomeAssistant(self.config_dir.name)
        loader.async_setup(self.hass)
        self.entries = ConfigEntries(self.hass, {})
        self.hass.config_entries = self.entries
        self.hass.data[DATA_COMPONENTS][f"{DOMAIN}.config_flow"] = config_flow_module
        self.setup_patch = patch.object(
            self.entries,
            "async_setup",
            new=AsyncMock(return_value=True),
        )
        self.save_patch = patch.object(
            self.entries,
            "_async_schedule_save",
            new=Mock(),
        )
        self.setup_patch.start()
        self.save_patch.start()
        self.addCleanup(self.setup_patch.stop)
        self.addCleanup(self.save_patch.stop)

    async def asyncTearDown(self) -> None:
        """Cancel any config flows retained by Home Assistant."""
        self.entries.flow.async_shutdown()

    async def test_import_creates_one_config_entry_with_yaml_data(self) -> None:
        """The first YAML import persists data and a second import is rejected."""
        data = {"lang": "zh", "ip": ["192.0.2.10"]}

        result = await self.entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_IMPORT},
            data=data,
        )
        duplicate_result = await self.entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_IMPORT},
            data={"lang": "en", "ip": []},
        )

        self.assertEqual(result["type"], "create_entry")
        entry = result["result"]
        self.assertEqual(entry.domain, DOMAIN)
        self.assertEqual(entry.source, SOURCE_IMPORT)
        self.assertEqual(entry.title, "CozyLife local")
        self.assertEqual(entry.data, data)
        self.assertEqual(self.entries.async_entries(DOMAIN), [entry])
        self.assertEqual(duplicate_result["type"], "abort")
        self.assertEqual(duplicate_result["reason"], "already_configured")

    async def test_user_flow_validates_addresses_and_creates_single_entry(self):
        """Require a source and persist de-duplicated manual addresses."""
        flow = await self.entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        self.assertEqual(flow["type"], "form")
        for address, error in (
            ("::1", "invalid_ip"),
            ("192.0.2.300", "invalid_ip"),
            ("", "address_required"),
        ):
            flow = await self.entries.flow.async_configure(
                flow["flow_id"], {"lang": "zh", "ip": address, "auto_discovery": False}
            )
            self.assertEqual(flow["errors"], {"ip": error})
        result = await self.entries.flow.async_configure(
            flow["flow_id"],
            {
                "lang": "zh",
                "ip": "192.0.2.10, 192.0.2.20\n192.0.2.10",
                "auto_discovery": False,
            },
        )
        self.assertEqual(result["type"], "create_entry")
        self.assertEqual(
            result["result"].data,
            {"lang": "zh", "ip": ["192.0.2.10", "192.0.2.20"], "auto_discovery": False},
        )
        duplicate = await self.entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        self.assertEqual(duplicate["reason"], "already_configured")

    async def test_yaml_priority_and_edit_after_removal(self):
        """The current file decides editability even for a previously imported entry."""
        created = await self.entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_IMPORT}, data={"lang": "en", "ip": []}
        )
        entry = created["result"]
        context = {"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
        data = {"lang": "zh", "ip": ["192.0.2.10"], "auto_discovery": False}
        await async_setup(self.hass, {DOMAIN: data})
        self.assertEqual(entry.data, data)
        blocked = await self.entries.flow.async_init(DOMAIN, context=context.copy())
        self.assertEqual(blocked["reason"], "yaml_managed")

        await async_setup(self.hass, {})
        form = await self.entries.flow.async_init(DOMAIN, context=context.copy())
        self.assertEqual(form["step_id"], "reconfigure")
        with patch.object(self.entries, "async_schedule_reload") as reload_entry:
            result = await self.entries.flow.async_configure(
                form["flow_id"], {"lang": "en", "auto_discovery": True}
            )
            reload_entry.assert_called_once_with(entry.entry_id)
        self.assertEqual(result["reason"], "reconfigure_successful")
        self.assertEqual(entry.data, {"lang": "en", "ip": [], "auto_discovery": True})
        self.assertEqual(self.entries.async_entries(DOMAIN), [entry])
