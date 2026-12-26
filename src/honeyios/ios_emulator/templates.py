"""Output templates rendered from the device state.

Layouts follow Cisco documentation closely enough to be believable; exact realism is not a goal.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta

from .ipv4 import classful_prefix, format_ip, in_subnet, mask_to_prefix, network_of, parse_ip, prefix_to_mask
from .persona import CdpNeighbor, Persona

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def _pad(text: str, width: int) -> str:
    return f"{text} " if len(text) >= width else text.ljust(width)


def _plural(n: int, unit: str) -> str:
    return f"{n} {unit}{'' if n == 1 else 's'}"


def uptime_text(start: datetime, now: datetime) -> str:
    minutes = max(0, ((now - start) // timedelta(milliseconds=1)) // 60000)
    weeks, minutes = divmod(minutes, 10080)
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    parts: list[str] = []
    if weeks:
        parts.append(_plural(weeks, "week"))
    if days:
        parts.append(_plural(days, "day"))
    if hours:
        parts.append(_plural(hours, "hour"))
    parts.append(_plural(minutes, "minute"))
    return ", ".join(parts)


def show_clock(now: datetime) -> str:
    day = DAYS[(now.weekday() + 1) % 7]
    ms = now.microsecond // 1000
    return (
        f"*{now.hour:02d}:{now.minute:02d}:{now.second:02d}.{ms:03d} UTC "
        f"{day} {MONTHS[now.month - 1]} {now.day} {now.year}"
    )


def show_version(cfg: Persona, now: datetime, extra_notes: list[str]) -> str:
    notes = [line for note in extra_notes for line in ("", note)]
    return "\n".join(
        [
            f"Cisco IOS Software, C2900 Software (C2900-UNIVERSALK9-M), Version {cfg.ios_version}, "
            "RELEASE SOFTWARE (fc2)",
            "Technical Support: http://www.cisco.com/techsupport",
            "Copyright (c) 1986-2012 by Cisco Systems, Inc.",
            "",
            "ROM: System Bootstrap, Version 15.0(1r)M15, RELEASE SOFTWARE (fc1)",
            "",
            f"{cfg.hostname} uptime is {uptime_text(datetime.fromisoformat(cfg.uptime_start), now)}",
            "System returned to ROM by power-on",
            f'System image file is "{cfg.image_file}"',
            "",
            f"Cisco {cfg.model} (revision 1.0) with 491520K/32768K bytes of memory.",
            f"Processor board ID {cfg.serial}",
            f"{len(cfg.interfaces)} Gigabit Ethernet interfaces",
            "DRAM configuration is 64 bits wide with parity enabled.",
            "255K bytes of non-volatile configuration memory.",
            "249856K bytes of ATA System CompactFlash 0 (Read/Write)",
            *notes,
            "",
            "Configuration register is 0x2102",
        ]
    )


def show_ip_interface_brief(cfg: Persona) -> str:
    header = f"{_pad('Interface', 23)}{_pad('IP-Address', 16)}{_pad('OK?', 4)}{_pad('Method', 7)}"
    lines = [f"{header}{_pad('Status', 22)}Protocol"]
    for iface in cfg.interfaces:
        status = "administratively down" if iface.shutdown else "up"
        protocol = "down" if iface.shutdown else "up"
        method = "manual" if iface.ip else "unset"
        address = iface.ip if iface.ip is not None else "unassigned"
        lines.append(
            f"{_pad(iface.name, 23)}{_pad(address, 16)}{_pad('YES', 4)}{_pad(method, 7)}{_pad(status, 22)}{protocol}"
        )
    return "\n".join(lines)


@dataclass(frozen=True)
class RouteEntry:
    code: str
    net: int
    prefix: int
    text: str


@dataclass(frozen=True)
class RoutingTable:
    entries: list[RouteEntry]
    gateway: str | None


def _ip(text: str) -> int:
    value = parse_ip(text)
    assert value is not None, text
    return value


def _prefix(mask: int) -> int:
    value = mask_to_prefix(mask)
    assert value is not None
    return value


def routing_table(cfg: Persona) -> RoutingTable:
    """Connected (C) and local (L) routes from interfaces that are up, plus static routes (S)
    whose next hop sits in a connected subnet."""
    entries: list[RouteEntry] = []
    connected: list[tuple[int, int]] = []

    for iface in cfg.interfaces:
        if iface.shutdown or not iface.ip or not iface.mask:
            continue
        ip = _ip(iface.ip)
        mask = _ip(iface.mask)
        prefix = _prefix(mask)
        connected.append((network_of(ip, mask), mask))
        entries.append(RouteEntry("C", network_of(ip, mask), prefix, f"is directly connected, {iface.name}"))
        entries.append(RouteEntry("L", ip, 32, f"is directly connected, {iface.name}"))

