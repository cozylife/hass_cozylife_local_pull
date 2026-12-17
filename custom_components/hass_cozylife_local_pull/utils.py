# -*- coding: utf-8 -*-
from collections.abc import Callable
from concurrent.futures import Future
from ipaddress import IPv4Address
import json
import threading
import time
import requests
import logging
from .const import (
    API_DOMAIN,
    LANG,
    SWITCH,
    SWITCH_TYPE_CODE,
)
_LOGGER = logging.getLogger(__name__)


def manual_addresses(value: str | list[str] | None) -> list[str]:
    """Normalize both form text and YAML addresses before starting any clients."""
    if value is None:
        return []
    if isinstance(value, str):
        value = value.replace(",", " ").split()
    if not isinstance(value, list) or not all(isinstance(ip, str) for ip in value):
        raise ValueError("Expected IPv4 addresses")
    return list(dict.fromkeys(str(IPv4Address(ip.strip())) for ip in value))


def masked_address(address: str) -> str:
    """Correlate discovery and connection logs without exposing a full address."""
    if not isinstance(address, str):
        return '***'
    suffix = address.rpartition('.')[2]
    return f'***.{suffix}' if suffix.isdecimal() and len(suffix) <= 3 else '***'


def masked_identifier(identifier: str) -> str:
    """Only include the suffix of a device or product identifier in logs."""
    return f'***{identifier[-4:]}' if len(identifier) > 4 else '***'


def get_sn() -> str:
    """
    message sn
    :return: str
    """
    return str(int(round(time.time() * 1000)))


SUPPORTED_LANGUAGES = ('zh', 'en', 'es', 'pt', 'ja', 'ru', 'nl', 'ko', 'fr', 'de')


def _fetch_pid_list(lang: str) -> list | None:
    """Fetch the localized catalog without changing the current cache."""
    try:
        res = requests.get(f'https://{API_DOMAIN}/api/v2/device_product/model', {
            'lang': lang
        }, timeout=3)
    except requests.RequestException:
        _LOGGER.exception('Failed to retrieve product metadata')
        return None

    if 200 != res.status_code:
        _LOGGER.info('Product request returned status %s', res.status_code)
        return None
    try:
        pid_list = json.loads(res.content)
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError):
        _LOGGER.info('Could not decode product response')
        return None

    if not isinstance(pid_list, dict):
        _LOGGER.info('Product response has an invalid shape')
        return None

    if pid_list.get('ret') != '1':
        return None

    if not isinstance(pid_list.get('info'), dict):
        return None

    if not isinstance(pid_list['info'].get('list'), list):
        return None

    return pid_list['info']['list']


Product = tuple[str, dict]
REFRESH_INTERVAL_SECONDS = 24 * 60 * 60
INITIAL_RETRY_SECONDS = 60


def product_language(lang: str) -> str:
    """Use the same supported language for storage and network requests."""
    return lang if lang in SUPPORTED_LANGUAGES else LANG


class ProductCache:
    """Share one localized catalog across all clients of a config entry."""

    def __init__(
        self,
        lang: str,
        saved: list | None = None,
        save: Callable[[list], None] | None = None,
    ) -> None:
        self._lang = product_language(lang)
        self._save = save
        self._index = build_product_index(saved)
        self._last_attempt: float | None = None
        self._lock = threading.Lock()
        self._load: Future[dict[str, Product]] | None = None

    def get_product(self, product_id: str) -> Product | None:
        """Only an unknown model may trigger a download on a handshake thread."""
        with self._lock:
            if product_id in self._index:
                return self._index[product_id]

            should_load = self._load is None
            if should_load:
                now = time.monotonic()
                interval = REFRESH_INTERVAL_SECONDS if self._index else INITIAL_RETRY_SECONDS
                if self._last_attempt is not None and now - self._last_attempt < interval:
                    return None
                self._last_attempt = now
                self._load = Future()
            load = self._load

        # A concurrent handshake may need a different model from the same list.
        if not should_load:
            return load.result().get(product_id)

        try:
            products = _fetch_pid_list(self._lang)
            index = build_product_index(products)
        except BaseException as err:
            with self._lock:
                self._load = None
            load.set_exception(err)
            raise

        with self._lock:
            if index:
                self._index = index
            self._load = None
        load.set_result(index)
        if index and products and self._save is not None:
            self._save(products)
        return index.get(product_id)


def switch_preset_value(value: object) -> int | None:
    """A valid eight-bit preset need not declare multiple switch channels."""
    if isinstance(value, str) and value.isdecimal() and len(value) <= 3:
        value = int(value)
    if type(value) is int and 0 <= value <= 255:
        return value
    return None


def build_product_index(product_list: object) -> dict[str, Product]:
    """Validate a complete catalog before replacing the last usable one."""
    if not isinstance(product_list, list):
        return {}
    index = {}
    for category in product_list:
        if (
            not isinstance(category, dict)
            or not isinstance(category.get('c'), str)
            or not category['c']
            or not isinstance(category.get('m'), list)
        ):
            _LOGGER.info('Product response has an invalid category')
            return {}

        for model in category['m']:
            if not isinstance(model, dict):
                _LOGGER.info('Product response has an invalid model')
                return {}
            if (
                not isinstance(model.get('pid'), str)
                or not model['pid']
                or not isinstance(model.get('i'), str)
                or not model['i']
                or not isinstance(model.get('n'), str)
                or not model['n']
                or not isinstance(model.get('dpid'), list)
                or any(type(dpid) is not int for dpid in model['dpid'])
            ):
                _LOGGER.info('Product response has an invalid model')
                return {}

            if category['c'] == SWITCH_TYPE_CODE:
                presets = model.get('p_c_d')
                if presets is not None and (
                    not isinstance(presets, dict)
                    or (SWITCH in presets and switch_preset_value(presets[SWITCH]) is None)
                ):
                    _LOGGER.info('Invalid switch product preset')
                    return {}

            # The handshake used to stop at the first match in response order.
            index.setdefault(model['pid'], (category['c'], model))

    return index
