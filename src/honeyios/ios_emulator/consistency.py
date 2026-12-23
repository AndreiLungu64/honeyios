"""Checks that the fake router's configuration is something a real router could have.

A networking-literate attacker or examiner would notice any of these mistakes.
"""

from dataclasses import dataclass

from .ipv4 import in_subnet, is_usable_host, mask_to_prefix, network_of, parse_ip, subnets_overlap
from .persona import Persona


@dataclass(frozen=True)
class Violation:
    rule: str
    detail: str


@dataclass(frozen=True)
class _Connected:
    name: str
    net: int
    mask: int
    up: bool


def check_consistency(config: Persona) -> list[Violation]:
    violations: list[Violation] = []
    connected: list[_Connected] = []

    for iface in config.interfaces:
        if iface.ip is None and iface.mask is None:
            continue
        ip = parse_ip(iface.ip if iface.ip is not None else "")
        mask = parse_ip(iface.mask if iface.mask is not None else "")
        if ip is None or mask is None:
            violations.append(Violation("address-format", f"{iface.name}: invalid address or mask"))
            continue
        if mask_to_prefix(mask) is None:
            violations.append(Violation("mask-contiguous", f"{iface.name}: mask {iface.mask} is not contiguous"))
            continue
        if not is_usable_host(ip, mask):
            violations.append(Violation("host-address", f"{iface.name}: {iface.ip} is a network or broadcast address"))
        for other in connected:
            if subnets_overlap(ip, mask, other.net, other.mask):
                violations.append(Violation("subnet-overlap", f"{iface.name} overlaps {other.name}"))
        connected.append(_Connected(iface.name, network_of(ip, mask), mask, not iface.shutdown))

    for route in config.static_routes:
        net = parse_ip(route.network)
        mask = parse_ip(route.mask)
        next_hop = parse_ip(route.next_hop)
        if net is None or mask is None or next_hop is None or mask_to_prefix(mask) is None:
            violations.append(Violation("route-format", f"ip route {route.network} {route.mask} {route.next_hop}"))
            continue
        if network_of(net, mask) != net:
            violations.append(Violation("route-network", f"{route.network} is not a network address for {route.mask}"))
        # The router can only reach a next hop that sits in one of its own connected subnets.
        if not any(in_subnet(next_hop, c.net, c.mask) for c in connected):
            violations.append(
                Violation("next-hop-unreachable", f"next hop {route.next_hop} is not in a connected subnet")
            )

    # Neighbours and ARP entries must sit in the subnet of the link they are seen on.
    by_name = {c.name: c for c in connected}
    for n in config.cdp_neighbors:
        link = by_name.get(n.local_interface)
        ip = parse_ip(n.ip)
        if link is None or ip is None or not in_subnet(ip, link.net, link.mask):
            violations.append(Violation("neighbor-subnet", f"{n.device_id}: {n.ip} is not on {n.local_interface}"))
    own = {iface.ip for iface in config.interfaces}
    for host in config.arp_hosts:
        ip = parse_ip(host)
        if ip is None or host in own or not any(in_subnet(ip, c.net, c.mask) for c in connected):
            violations.append(Violation("arp-host", f"{host} is not another host on a connected subnet"))

    return violations
