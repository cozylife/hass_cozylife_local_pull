"""Manage one CozyLife entry from configuration.yaml or Home Assistant forms."""

from __future__ import annotations

from ipaddress import IPv4Address
from typing import Any

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig
import voluptuous as vol

from .const import DOMAIN, LANG
from .utils import SUPPORTED_LANGUAGES, product_language


class CozyLifeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Keep the same entry and registry identities when switching configuration sources."""

    VERSION = 1

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        """Create the single config entry from YAML settings."""
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")
        return self.async_create_entry(title="CozyLife local", data=import_data)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer setup only when no imported or manually added entry exists."""
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")
        return self._show_settings("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow editing a former import after its YAML section has been removed."""
        return self._show_settings(
            "reconfigure", user_input, self._get_reconfigure_entry()
        )

    def _show_settings(
        self,
        step: str,
        user_input: dict[str, Any] | None,
        entry: config_entries.ConfigEntry | None = None,
    ) -> ConfigFlowResult:
        """Validate manual addresses before creating or reloading an entry."""
        if self.hass.data.get(DOMAIN, {}).get("yaml_managed"):
            return self.async_abort(reason="yaml_managed")

        errors = {}
        current = entry.data if entry else {}
        values = {
            "lang": product_language(current.get("lang", LANG)),
            "auto_discovery": current.get("auto_discovery", True),
            "ip": "\n".join(current.get("ip", [])),
        }
        if user_input is not None:
            values.update(user_input)
            addresses = user_input.get("ip", "").replace(",", " ").split()
            try:
                ips = list(dict.fromkeys(str(IPv4Address(ip)) for ip in addresses))
            except ValueError:
                errors["ip"] = "invalid_ip"
            else:
                if ips or user_input["auto_discovery"]:
                    data = {**user_input, "ip": ips}
                    if entry is not None:
                        return self.async_update_reload_and_abort(entry, data=data)
                    return self.async_create_entry(title="CozyLife local", data=data)
                errors["ip"] = "address_required"

        schema = vol.Schema(
            {
                vol.Required("lang", default=LANG): vol.In(SUPPORTED_LANGUAGES),
                vol.Required("auto_discovery", default=True): bool,
                vol.Optional("ip"): TextSelector(TextSelectorConfig(multiline=True)),
            }
        )
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(schema, values),
            errors=errors,
        )
