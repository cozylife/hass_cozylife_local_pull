"""Set up CozyLife discovery, clients, and Home Assistant platforms."""
from __future__ import annotations

from datetime import timedelta
from functools import partial
import logging
import threading
from typing import Callable

from homeassistant.config_entries import ConfigEntry, SOURCE_IMPORT
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
import voluptuous as vol

from .const import (
    DOMAIN,
    LANG
)
from .device import CozyLifeDevice, registered_devices, reported_versions
from .udp_discover import get_ip
from .tcp_client import tcp_client
from .utils import (
    Product, ProductCache, manual_addresses, masked_address, masked_identifier,
    product_language,
)


DISCOVERY_INTERVAL = timedelta(seconds=60)
PLATFORMS = (Platform.LIGHT, Platform.SWITCH, Platform.NUMBER, Platform.SENSOR)
_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Import current YAML settings before Home Assistant loads config entries."""
    # Entry source records its origin, not whether YAML still manages it.
    hass.data[DOMAIN] = {"yaml_managed": DOMAIN in config}
    if DOMAIN not in config:
        return True

    domain_config = config[DOMAIN] or {}
    try:
        addresses = manual_addresses(domain_config.get("ip"))
    except ValueError:
        _LOGGER.error("Invalid device address in configuration.yaml")
        return False
    entry_data = {
        'lang': domain_config.get('lang') or LANG,
        'ip': addresses,
    }
    if "auto_discovery" in domain_config:
        try:
            entry_data["auto_discovery"] = cv.boolean(domain_config["auto_discovery"])
        except vol.Invalid:
            _LOGGER.error("Invalid auto_discovery value in configuration.yaml")
            return False
        if not entry_data["auto_discovery"] and not entry_data["ip"]:
            _LOGGER.error("At least one address is required when discovery is disabled")
            return False
    entries = hass.config_entries.async_entries(DOMAIN)
    if entries:
        hass.config_entries.async_update_entry(entries[0], data=entry_data)
        return True

    hass.async_create_task(
        hass.config_entries.flow.async_init(
            DOMAIN,
            context={'source': SOURCE_IMPORT},
            data=entry_data,
        ),
        eager_start=True,
    )
    return True


def register_device_callback(
    state: dict, callback: Callable[[CozyLifeDevice], None]
) -> None:
    """Register a platform for existing and subsequently ready devices."""
    with state['lock']:
        if state['stopped']:
            return
        state['device_callbacks'].append(callback)
        devices = list(state['devices'].values())

    for device in devices:
        with state['lock']:
            if state['stopped']:
                return
        try:
            callback(device)
        except Exception:
            _LOGGER.exception('Device callback failed for %r', masked_identifier(device.device_id))


def _register_ready_device(state: dict, client: tcp_client) -> None:
    """Publish one transport as a device after its handshake completes."""
    with state['lock']:
        if state['stopped']:
            return
        client.on_reconnect = state.get('sync_versions')
        existing_device = state['devices'].get(client.device_id)
        if existing_device is not None:
            callbacks = []
        else:
            device = CozyLifeDevice(client)
            state['devices'][device.device_id] = device
            callbacks = list(state['device_callbacks'])

    if existing_device is not None:
        replaced_client = existing_device.replace_client(client)
        if replaced_client is None:
            return
        if client.on_reconnect:
            client.on_reconnect(client)
        _LOGGER.debug('Replaced connection for existing did=%r', masked_identifier(client.device_id))

        with state['lock']:
            if replaced_client in state['tcp_client']:
                client_index = state['tcp_client'].index(replaced_client)
                state['tcp_client'].pop(client_index)
                replaced_ip = state['ip'].pop(client_index)
                state['known_ips'].discard(replaced_ip)

        try:
            replaced_client.close()
        except Exception:
            _LOGGER.exception(
                'Failed to close replaced client for %r', masked_identifier(client.device_id)
            )
        return

    _LOGGER.debug('Registered device did=%r', masked_identifier(device.device_id))
    for callback in callbacks:
        with state['lock']:
            if state['stopped']:
                return
        try:
            callback(device)
        except Exception:
            _LOGGER.exception('Device callback failed for %r', masked_identifier(device.device_id))


def _lookup_product(state: dict, device_id: str, product_id: str) -> Product | None:
    """Keep reconnects on their registered model, even after a catalog change."""
    with state['lock']:
        device = state['devices'].get(device_id)
    if device is not None:
        if device.product[1]['pid'] != product_id:
            _LOGGER.info('Product identity mismatch for did=%r', masked_identifier(device_id))
            return None
        return device.product

    # A catalog miss may need a network request. Never hold the device lock here.
    return state['products'].get_product(product_id)


def _add_new_clients(state: dict, ips: list[str]) -> None:
    """Create one client per new address and notify loaded platforms."""
    for ip in dict.fromkeys(ips):
        with state['lock']:
            if state['stopped']:
                return
            if ip in state['known_ips']:
                continue
            state['known_ips'].add(ip)

        try:
            _LOGGER.debug('Creating connection for address=%s', masked_address(ip))
            client = tcp_client(ip, partial(_lookup_product, state))
        except Exception:
            with state['lock']:
                state['known_ips'].discard(ip)
            _LOGGER.exception('Failed to create client for %s', masked_address(ip))
            continue

        with state['lock']:
            stopped = state['stopped']
            if not stopped:
                state['ip'].append(ip)
                state['tcp_client'].append(client)

        if stopped:
            try:
                client.close()
            except Exception:
                _LOGGER.exception('Failed to close late client for %s', masked_address(ip))
            continue

        client.add_ready_callback(
            lambda ready_client: _register_ready_device(state, ready_client)
        )


def _discover_new_clients(
    state: dict, configured_ips: tuple[str, ...]
) -> None:
    """Discover devices while participating in the shutdown barrier."""
    with state['discovery_lock']:
        with state['lock']:
            if state['stopped']:
                return
        discovered = get_ip() if state.get("auto_discovery", True) else []
        with state['lock']:
            state['discovered_ips'] = set(discovered)
        _add_new_clients(state, [*discovered, *configured_ips])


def _schedule_periodic_discovery(
    hass: HomeAssistant,
    state: dict,
    configured_ips: tuple[str, ...],
) -> Callable[[], None]:
    """Schedule blocking discovery in Home Assistant's executor."""
    async def async_discover(_now) -> None:
        await hass.async_add_executor_job(
            _discover_new_clients, state, configured_ips
        )

    return async_track_time_interval(
        hass,
        async_discover,
        DISCOVERY_INTERVAL,
        cancel_on_shutdown=True,
    )


def _signal_clients(state: dict) -> list[tcp_client]:
    """Stop admission before any blocking client cleanup begins."""
    with state['lock']:
        state['stopped'] = True
        clients = list(state['tcp_client'])

    for client in clients:
        try:
            client.signal_stop()
        except Exception:
            _LOGGER.exception('Failed to signal client stop for %s', client)
    return clients


def _close_clients(state: dict) -> None:
    """Stop all network clients owned by this integration."""
    clients = _signal_clients(state)

    # An admitted discovery closes any client constructed across the stop
    # boundary before releasing this barrier.
    with state['discovery_lock']:
        pass

    for client in clients:
        try:
            client.close()
        except Exception:
            _LOGGER.exception('Failed to close client %s', client)


async def _async_load_products(hass: HomeAssistant, lang: str) -> ProductCache:
    """Restore only this language before any client can start a handshake."""
    lang = product_language(lang)
    store = Store(
        hass, 1, f'{DOMAIN}.products.{lang}',
        atomic_writes=True, serialize_in_event_loop=False,
    )
    try:
        saved = await store.async_load()
    except Exception:
        _LOGGER.warning('Could not read the %s product cache', lang, exc_info=True)
        saved = None

    async def async_save(products: list) -> None:
        """A storage error must not discard the usable in-memory catalog."""
        try:
            await store.async_save(products)
        except Exception:
            _LOGGER.exception('Could not save the %s product cache', lang)

    def save(products: list) -> None:
        # The handshake runs on a connection thread, Store runs on the event loop.
        hass.create_task(async_save(products))

    return ProductCache(lang, saved, save)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Own discovery, devices, and entity platforms for one imported entry."""
    def sync_versions(client: tcp_client) -> None:
        """Update the existing registry entry after a verified reconnect or address change."""
        if state["stopped"]:
            return
        registry = dr.async_get(hass)
        device = registered_devices(registry, entry.entry_id).get(client.device_id)
        if device is None:
            return
        changes = {
            field: value for field, value in reported_versions(client).items()
            if getattr(device, field) != value
        }
        if changes:
            registry.async_update_device(device.id, **changes)

    # Older imports can contain non-string values. Keep valid targets editable.
    configured_ips = tuple(ip for ip in entry.data.get("ip", []) if isinstance(ip, str))
    state = {
        'products': await _async_load_products(hass, entry.data.get('lang') or LANG),
        'ip': [],
        'known_ips': set(),
        'auto_discovery': entry.data.get('auto_discovery', True),
        'discovered_ips': set(),
        'sync_versions': partial(hass.loop.call_soon_threadsafe, sync_versions),
        'tcp_client': [],
        'devices': {},
        'device_callbacks': [],
        'lock': threading.RLock(),
        'discovery_lock': threading.RLock(),
        'stopped': False,
        'cancel_discovery': None,
        'remove_stop_listener': None,
    }
    entry.runtime_data = state

    async def handle_stop(_event) -> None:
        """Reject new work immediately, then close clients outside the loop."""
        _signal_clients(state)
        await hass.async_add_executor_job(_close_clients, state)

    try:
        state['remove_stop_listener'] = hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP,
            handle_stop,
        )
        await hass.async_add_executor_job(
            _discover_new_clients, state, configured_ips
        )
        with state['lock']:
            if state['stopped']:
                return True

        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        with state['lock']:
            if state['stopped'] or hass.is_stopping:
                return True
            state['cancel_discovery'] = _schedule_periodic_discovery(
                hass, state, configured_ips
            )
        return True
    except Exception:
        if remove_stop_listener := state['remove_stop_listener']:
            remove_stop_listener()
            state['remove_stop_listener'] = None
        _signal_clients(state)
        await hass.async_add_executor_job(_close_clients, state)
        raise


async def async_unload_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Unload platforms before releasing discovery and network resources."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False

    state = entry.runtime_data
    if cancel_discovery := state['cancel_discovery']:
        cancel_discovery()
        state['cancel_discovery'] = None
    if remove_stop_listener := state['remove_stop_listener']:
        remove_stop_listener()
        state['remove_stop_listener'] = None
    await hass.async_add_executor_job(_close_clients, state)
    return True
