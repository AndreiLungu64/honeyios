"""IPv4 helpers (CCNA concept: addresses and subnet masks).

Addresses are handled as unsigned 32-bit integers.
"""

import re

_OCTET = re.compile(r"^[0-9]{1,3}$")
_ALL_ONES = 0xFFFFFFFF


def parse_ip(text: str) -> int | None:
    parts = text.strip().split(".")
    if len(parts) != 4:
        return None
    value = 0
    for part in parts:
        if not _OCTET.match(part):
            return None
        octet = int(part)
        if octet > 255:
            return None
        value = value * 256 + octet
    return value


def format_ip(value: int) -> str:
    return ".".join(str((value >> shift) & 255) for shift in (24, 16, 8, 0))


def mask_to_prefix(mask: int) -> int | None:
    """A valid mask is a run of 1-bits followed by 0-bits, e.g. 255.255.255.0 = /24."""
    inverted = ~mask & _ALL_ONES
    if inverted & (inverted + 1) & _ALL_ONES:
        return None
    prefix = 0
    for bit in range(31, -1, -1):
        if (mask >> bit) & 1:
            prefix += 1
        else:
            break
    return prefix


def prefix_to_mask(prefix: int) -> int:
    return 0 if prefix == 0 else (_ALL_ONES << (32 - prefix)) & _ALL_ONES


def network_of(ip: int, mask: int) -> int:
    return ip & mask


def broadcast_of(ip: int, mask: int) -> int:
    return network_of(ip, mask) | (~mask & _ALL_ONES)


def is_usable_host(ip: int, mask: int) -> bool:
    """True when ip is a host address inside its subnet (not the network or broadcast address).

    /31 and /32 have no separate network/broadcast addresses.
    """
    prefix = mask_to_prefix(mask)
    if prefix is None:
        return False
    if prefix >= 31:
        return True
    return ip not in (network_of(ip, mask), broadcast_of(ip, mask))


def in_subnet(ip: int, network: int, mask: int) -> bool:
    return network_of(ip, mask) == network_of(network, mask)


def subnets_overlap(net_a: int, mask_a: int, net_b: int, mask_b: int) -> bool:
    prefix_a, prefix_b = mask_to_prefix(mask_a), mask_to_prefix(mask_b)
    assert prefix_a is not None and prefix_b is not None
    shorter = mask_a if prefix_a <= prefix_b else mask_b
    return network_of(net_a, shorter) == network_of(net_b, shorter)


def classful_prefix(ip: int) -> int:
    """Classful network size of an address (used by `show ip route` to group subnets)."""
    first = ip >> 24
    if first < 128:
        return 8
    if first < 192:
        return 16
    return 24
