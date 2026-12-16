"""Discover CozyLife devices on the local network within a bounded interval."""

import json
import logging
import socket
import time

from .utils import get_sn, masked_address, masked_identifier


_LOGGER = logging.getLogger(__name__)
DISCOVERY_COLLECTION_TIMEOUT_SECONDS = 1.1
BROADCAST_INTERVAL_SECONDS = 0.25
MAX_DISCOVERED_DEVICES = 255


def _discovery_message(
    data: bytes, request_sequence_number: str, address: str
) -> dict | None:
    """Accept only successful replies belonging to this discovery round."""
    try:
        response = json.loads(data)
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError, RecursionError):
        _LOGGER.debug('Discovery rejected from %s: invalid JSON', masked_address(address))
        return None

    if not isinstance(response, dict):
        _LOGGER.debug('Discovery rejected from %s: invalid packet', masked_address(address))
        return None

    message = response.get('msg')
    if (
        type(response.get('cmd')) is not int
        or response['cmd'] != 0
        or type(response.get('pv')) is not int
        or response['pv'] != 0
        or not isinstance(response.get('sn'), str)
        or response['sn'] != request_sequence_number
        or type(response.get('res')) is not int
        or response['res'] != 0
    ):
        _LOGGER.debug(
            'Discovery rejected from %s: invalid header or sequence',
            masked_address(address),
        )
        return None
    if (
        not isinstance(message, dict)
        or not isinstance(message.get('did'), str)
        or not message['did']
        or not isinstance(message.get('pid'), str)
        or not message['pid']
    ):
        _LOGGER.debug('Discovery rejected from %s: invalid identity', masked_address(address))
        return None

    return message


def get_ip() -> list[str]:
    """Space out three broadcasts so a device can miss one and still respond."""
    server = None
    addresses = []
    try:
        server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

        request_sequence_number = get_sn()
        request_payload = json.dumps(
            {'cmd': 0, 'pv': 0, 'sn': request_sequence_number, 'msg': {}},
            separators=(',', ':'),
        ).encode('utf-8')

        # Each receive deadline is also the next send time, even during a
        # continuous stream of duplicates or invalid replies.
        start = time.monotonic()
        for offset in (
            BROADCAST_INTERVAL_SECONDS,
            2 * BROADCAST_INTERVAL_SECONDS,
            DISCOVERY_COLLECTION_TIMEOUT_SECONDS,
        ):
            deadline = start + offset
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                continue
            server.settimeout(remaining)
            server.sendto(request_payload, ('255.255.255.255', 6095))

            while (remaining := deadline - time.monotonic()) > 0:
                if len(addresses) >= MAX_DISCOVERED_DEVICES:
                    # Stop reading at capacity, but keep the remaining broadcasts spaced.
                    if offset < DISCOVERY_COLLECTION_TIMEOUT_SECONDS:
                        time.sleep(remaining)
                    break
                server.settimeout(remaining)
                try:
                    data, addr = server.recvfrom(1024)
                except socket.timeout:
                    break

                message = _discovery_message(data, request_sequence_number, addr[0])
                if message is None or addr[0] in addresses:
                    continue
                addresses.append(addr[0])
                _LOGGER.debug(
                    'Discovered address=%s did=%r pid=%r',
                    masked_address(addr[0]),
                    masked_identifier(message['did']),
                    masked_identifier(message['pid']),
                )

        if not addresses:
            _LOGGER.warning('No valid device replies to discovery broadcasts')
        return addresses
    except OSError as err:
        _LOGGER.warning('UDP discovery failed: %s', err)
        return addresses
    finally:
        if server is not None:
            try:
                server.close()
            except OSError as err:
                _LOGGER.warning(
                    'Failed to close UDP discovery socket: %s', err
                )
