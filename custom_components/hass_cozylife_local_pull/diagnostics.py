"""Describe the latest discovery and registration results without network probes."""

from collections import Counter
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .device import registered_devices
from .utils import masked_address, masked_identifier


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Report only masked targets, connection stages and actual registry counts."""
    if not (state := getattr(entry, "runtime_data", None)):
        return {"runtime_available": False}

    configured = {ip for ip in entry.data.get("ip", []) if isinstance(ip, str)}
    with state["lock"]:
        discovery = state["auto_discovery"]
        discovered = state["discovered_ips"].copy()
        clients = dict(zip(state["ip"], state["tcp_client"], strict=True))

    devices = registered_devices(dr.async_get(hass), entry.entry_id)
    counts = Counter(
        entity.device_id
        for entity in er.async_entries_for_config_entry(
            er.async_get(hass), entry.entry_id
        )
        if entity.device_id
    )
    targets = []
    # Include addresses whose client could not be constructed in this round.
    for address in sorted(configured | discovered | clients.keys()):
        client = clients.get(address)
        did = client.device_id if client else ""
        device = devices.get(did)
        targets.append(
            {
                "address": masked_address(address),
                "configured": address in configured,
                "discovery_reply": address in discovered if discovery else None,
                "connection_stage": client.connection_stage if client else "no_client",
                "device": masked_identifier(did) if did else None,
                "registered_entities": counts[device.id] if device else 0,
            }
        )

    return {
        "runtime_available": True,
        "auto_discovery": discovery,
        "discovery_replies": len(discovered) if discovery else None,
        "targets": targets,
    }
