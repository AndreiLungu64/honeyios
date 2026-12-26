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

    gateway: str | None = None
    for route in cfg.static_routes:
        net = _ip(route.network)
        mask = _ip(route.mask)
        hop = _ip(route.next_hop)
        if not any(in_subnet(hop, c_net, c_mask) for c_net, c_mask in connected):
            continue
        prefix = _prefix(mask)
        if prefix == 0:
            gateway = route.next_hop
            entries.append(RouteEntry("S*", 0, 0, f"[1/0] via {route.next_hop}"))
        else:
            entries.append(RouteEntry("S", net, prefix, f"[1/0] via {route.next_hop}"))
    return RoutingTable(entries, gateway)


def show_ip_route(cfg: Persona) -> str:
    table = routing_table(cfg)
    lines = [
        "Codes: L - local, C - connected, S - static, R - RIP, M - mobile, B - BGP",
        "       D - EIGRP, EX - EIGRP external, O - OSPF, IA - OSPF inter area",
        "       N1 - OSPF NSSA external type 1, N2 - OSPF NSSA external type 2",
        "       E1 - OSPF external type 1, E2 - OSPF external type 2",
        "       i - IS-IS, su - IS-IS summary, L1 - IS-IS level-1, L2 - IS-IS level-2",
        "       ia - IS-IS inter area, * - candidate default, U - per-user static route",
        "       o - ODR, P - periodic downloaded static route, H - NHRP, l - LISP",
        "       + - replicated route, % - next hop override",
        "",
        f"Gateway of last resort is {table.gateway} to network 0.0.0.0"
        if table.gateway
        else "Gateway of last resort is not set",
        "",
    ]

    for e in (x for x in table.entries if x.prefix == 0):
        lines.append(f"{_pad(e.code, 6)}0.0.0.0/0 {e.text}")

    # Group the other routes under their classful network, as IOS does.
    groups: dict[int, list[RouteEntry]] = {}
    for e in (x for x in table.entries if x.prefix > 0):
        major = network_of(e.net, prefix_to_mask(classful_prefix(e.net)))
        groups.setdefault(major, []).append(e)
    for major, group in sorted(groups.items()):
        classful = classful_prefix(major)
        masks = {e.prefix for e in group}
        header = (
            f"is variably subnetted, {len(group)} subnets, {len(masks)} masks"
            if len(masks) > 1
            else f"is subnetted, {len(group)} subnets"
        )
        lines.append(f"      {format_ip(major)}/{classful} {header}")
        for e in sorted(group, key=lambda r: (r.net, r.prefix)):
            lines.append(f"{_pad(e.code, 9)}{format_ip(e.net)}/{e.prefix} {e.text}")
    return "\n".join(lines)


def config_text(cfg: Persona) -> str:
    out = [
        "!",
        f"version {cfg.ios_version.split('(')[0]}",
        "service timestamps debug datetime msec",
        "service timestamps log datetime msec",
        "no service password-encryption",
        "!",
        f"hostname {cfg.hostname}",
        "!",
        "boot-start-marker",
        "boot-end-marker",
        "!",
        f"enable secret 5 {cfg.enable_secret_hash}",
        "!",
        "no aaa new-model",
        "!",
    ]
    out.extend(f"username {user.name} secret 5 {user.secret_hash}" for user in cfg.users)
    out.extend(["!", "ip cef", "no ipv6 cef", "!"])
    for iface in cfg.interfaces:
        out.append(f"interface {iface.name}")
        if iface.description:
            out.append(f" description {iface.description}")
        if iface.ip and iface.mask:
            out.append(f" ip address {iface.ip} {iface.mask}")
        else:
            out.append(" no ip address")
        if iface.shutdown:
            out.append(" shutdown")
        out.extend([" duplex auto", " speed auto", "!"])
    out.extend(["ip forward-protocol nd", "!", "no ip http server", "!"])
    out.extend(f"ip route {r.network} {r.mask} {r.next_hop}" for r in cfg.static_routes)
    out.append("!")
    out.extend(f"access-list {acl.id} {entry}" for acl in cfg.access_lists for entry in acl.entries)
    out.append("!")
    if cfg.banner_motd:
        out.append(f"banner motd ^C{cfg.banner_motd}^C")
    out.extend(["!", "line con 0", "line aux 0", "line vty 0 4", " login local", " transport input ssh telnet", "!"])
    out.append("end")
    return "\n".join(out)


def show_running_config(cfg: Persona) -> str:
    body = config_text(cfg)
    return f"Building configuration...\n\nCurrent configuration : {len(body)} bytes\n{body}"


def show_startup_config(cfg: Persona) -> str:
    body = config_text(cfg)
    return f"Using {len(body)} out of 262136 bytes\n{body}"


def show_access_lists(cfg: Persona) -> str:
    lines: list[str] = []
    for acl in cfg.access_lists:
        lines.append(f"{'Standard' if acl.id < 100 else 'Extended'} IP access list {acl.id}")
        lines.extend(f"    {(i + 1) * 10} {entry}" for i, entry in enumerate(acl.entries))
    return "\n".join(lines)


# --- Commands added after the first real LLM runs (Phase 6). Every number below is derived from the
# persona and the clock, so repeated commands agree with each other and counters grow with uptime.


def _seed(*parts: str) -> int:
    return int.from_bytes(hashlib.sha256("|".join(parts).encode()).digest()[:8], "big")


def _mac(prefix: str, value: int) -> str:
    """A MAC address in IOS notation, e.g. 0026.0b3c.4d00."""
    digits = f"{prefix}{value:0{12 - len(prefix)}x}"[-12:]
    return f"{digits[0:4]}.{digits[4:8]}.{digits[8:12]}"


def interface_mac(cfg: Persona, index: int) -> str:
    # Onboard ports share a chassis base address and count up from it (00:26:0B is a Cisco prefix).
    base = (_seed(cfg.serial) & 0xFFFF) << 8
    return _mac("00260b", base + index)


def host_mac(ip: str) -> str:
    vendors = ("f8bc12", "3c5282", "b42e99", "a0e0af", "70f35a")
    seed = _seed(ip)
    return _mac(vendors[seed % len(vendors)], seed >> 8 & 0xFFFFFF)


def _uptime_s(cfg: Persona, now: datetime) -> int:
    return max(0, int((now - datetime.fromisoformat(cfg.uptime_start)).total_seconds()))


def log_time(ts: datetime) -> str:
    """Syslog timestamp ("service timestamps log datetime msec", clock not synchronised)."""
    return f"*{MONTHS[ts.month - 1]} {ts.day:2d} {ts:%H:%M:%S}.{ts.microsecond // 1000:03d}"


def _short_if(name: str) -> str:
    return name.replace("GigabitEthernet", "Gig ")


def _iface_status(shutdown: bool) -> str:
    return "administratively down, line protocol is down" if shutdown else "up, line protocol is up"


def show_interfaces(cfg: Persona, now: datetime, only: str | None = None) -> str:
    up_s = _uptime_s(cfg, now)
    blocks: list[str] = []
    for index, iface in enumerate(cfg.interfaces):
        if only is not None and iface.name != only:
            continue
        mac = interface_mac(cfg, index)
        seed = _seed(cfg.serial, iface.name)
        if iface.shutdown:
            pps_in = pps_out = size = 0
        else:
            pps_in, pps_out, size = 2 + seed % 40, 1 + (seed >> 8) % 30, 300 + (seed >> 16) % 600
        packets_in, packets_out = up_s * pps_in, up_s * pps_out
        lines = [
            f"{iface.name} is {_iface_status(iface.shutdown)} ",
            f"  Hardware is CN Gigabit Ethernet, address is {mac} (bia {mac})",
        ]
        if iface.description:
            lines.append(f"  Description: {iface.description}")
        if iface.ip and iface.mask:
            lines.append(f"  Internet address is {iface.ip}/{_prefix(_ip(iface.mask))}")
        lines += [
            "  MTU 1500 bytes, BW 1000000 Kbit/sec, DLY 10 usec, ",
            "     reliability 255/255, txload 1/255, rxload 1/255",
            "  Encapsulation ARPA, loopback not set",
            "  Keepalive set (10 sec)",
            f"  {'Auto Duplex, Auto Speed' if iface.shutdown else 'Full Duplex, 1Gbps'}, media type is RJ45",
            "  output flow-control is unsupported, input flow-control is unsupported",
            "  ARP type: ARPA, ARP Timeout 04:00:00",
            "  Last input never, output never, output hang never"
            if iface.shutdown
            else "  Last input 00:00:00, output 00:00:00, output hang never",
            '  Last clearing of "show interface" counters never',
            "  Input queue: 0/75/0/0 (size/max/drops/flushes); Total output drops: 0",
            "  Queueing strategy: fifo",
            "  Output queue: 0/40 (size/max)",
            f"  5 minute input rate {pps_in * size * 8} bits/sec, {pps_in} packets/sec",
            f"  5 minute output rate {pps_out * size * 8} bits/sec, {pps_out} packets/sec",
            f"     {packets_in} packets input, {packets_in * size} bytes, 0 no buffer",
            f"     Received {packets_in // 15} broadcasts (0 IP multicasts)",
            "     0 runts, 0 giants, 0 throttles ",
            "     0 input errors, 0 CRC, 0 frame, 0 overrun, 0 ignored",
            f"     0 watchdog, {packets_in // 40} multicast, 0 pause input",
            f"     {packets_out} packets output, {packets_out * size} bytes, 0 underruns",
            "     0 output errors, 0 collisions, 1 interface resets",
            "     0 unknown protocol drops",
            "     0 babbles, 0 late collision, 0 deferred",
            f"     {0 if iface.shutdown else 1} lost carrier, 0 no carrier, 0 pause output",
            "     0 output buffer failures, 0 output buffers swapped out",
        ]
        blocks.append("\n".join(lines))
    return "\n".join(blocks)


def show_ip_interface(cfg: Persona, only: str | None = None) -> str:
    blocks: list[str] = []
    for iface in cfg.interfaces:
        if only is not None and iface.name != only:
            continue
        head = f"{iface.name} is {_iface_status(iface.shutdown)}"
        if not (iface.ip and iface.mask):
            blocks.append(f"{head}\n  Internet protocol processing disabled")
            continue
        blocks.append(
            "\n".join(
                [
                    head,
                    f"  Internet address is {iface.ip}/{_prefix(_ip(iface.mask))}",
                    "  Broadcast address is 255.255.255.255",
                    "  Address determined by non-volatile memory",
                    "  MTU is 1500 bytes",
                    "  Helper address is not set",
                    "  Directed broadcast forwarding is disabled",
                    "  Outgoing access list is not set",
                    "  Inbound  access list is not set",
                    "  Proxy ARP is enabled",
                    "  Local Proxy ARP is disabled",
                    "  Security level is default",
                    "  Split horizon is enabled",
                    "  ICMP redirects are always sent",
                    "  ICMP unreachables are always sent",
                    "  ICMP mask replies are never sent",
                    "  IP fast switching is enabled",
                    "  IP Flow switching is disabled",
                    "  IP CEF switching is enabled",
                    "  IP CEF switching turbo vector",
                    "  IP multicast fast switching is enabled",
                    "  IP multicast distributed fast switching is disabled",
                    "  Router Discovery is disabled",
                    "  IP output packet accounting is disabled",
                    "  IP access violation accounting is disabled",
                    "  TCP/IP header compression is disabled",
                    "  RTP/IP header compression is disabled",
                    "  Policy routing is disabled",
                    "  Network address translation is disabled",
                    "  BGP Policy Mapping is disabled",
                    "  Input features: MCI Check",
                ]
            )
        )
    return "\n".join(blocks)


def _cdp_visible(cfg: Persona) -> list[tuple[int, CdpNeighbor]]:
    """Neighbours on links that are up; a shut interface hears nothing."""
    up = {i.name for i in cfg.interfaces if not i.shutdown}
    return [(_seed(n.device_id), n) for n in cfg.cdp_neighbors if n.local_interface in up]


def _holdtime(seed: int, now: datetime) -> int:
    # CDP advertises every 60 s with a 180 s holdtime, so the remaining time cycles between 121 and 180.
    return 180 - (now.second + seed) % 60


def show_cdp_neighbors(cfg: Persona, now: datetime) -> str:
    lines = [
        "Capability Codes: R - Router, T - Trans Bridge, B - Source Route Bridge",
        "                  S - Switch, H - Host, I - IGMP, r - Repeater, P - Phone, ",
        "                  D - Remote, C - CVTA, M - Two-port Mac Relay ",
        "",
        "Device ID        Local Intrfce     Holdtme    Capability  Platform  Port ID",
    ]
    for seed, n in _cdp_visible(cfg):
        lines.append(
            f"{_pad(n.device_id, 17)}{_pad(_short_if(n.local_interface), 18)}{_pad(str(_holdtime(seed, now)), 11)}"
            f"{n.capabilities.rjust(10)}  {_pad(n.platform[:9], 10)}{_short_if(n.port_id)}"
        )
    return "\n".join(lines)


def show_cdp_neighbors_detail(cfg: Persona, now: datetime) -> str:
    names = {"R": "Router", "T": "Trans-Bridge", "B": "Source-Route-Bridge", "S": "Switch", "I": "IGMP", "H": "Host"}
    blocks: list[str] = []
    for seed, n in _cdp_visible(cfg):
        caps = " ".join(names.get(c, c) for c in n.capabilities.split())
        blocks.append(
            "\n".join(
                [
                    "-------------------------",
                    f"Device ID: {n.device_id}",
                    "Entry address(es): ",
                    f"  IP address: {n.ip}",
                    f"Platform: cisco {n.platform},  Capabilities: {caps} ",
                    f"Interface: {n.local_interface},  Port ID (outgoing port): {n.port_id}",
                    f"Holdtime : {_holdtime(seed, now)} sec",
                    "",
                    "Version :",
                    n.software,
                    "Technical Support: http://www.cisco.com/techsupport",
                    "Copyright (c) 1986-2019 by Cisco Systems, Inc.",
                    "",
                    "advertisement version: 2",
                    "Duplex: full",
                    "",
                ]
            )
        )
    return "\n".join(blocks)


def show_ip_arp(cfg: Persona, now: datetime) -> str:
    """The router's own addresses, its neighbours and the known hosts, on links that are up."""
    rows: list[tuple[int, str, str, str, str]] = []
    up = [(i, iface) for i, iface in enumerate(cfg.interfaces) if not iface.shutdown and iface.ip and iface.mask]
    others = [n.ip for n in cfg.cdp_neighbors] + list(cfg.arp_hosts)
    minutes = int(now.timestamp() // 60)
    for index, iface in up:
        assert iface.ip is not None and iface.mask is not None
        net, mask = network_of(_ip(iface.ip), _ip(iface.mask)), _ip(iface.mask)
        rows.append((_ip(iface.ip), iface.ip, "-", interface_mac(cfg, index), iface.name))
        for host in others:
            if in_subnet(_ip(host), net, mask) and host != iface.ip:
                age = str((minutes + _seed(host)) % 240)
                rows.append((_ip(host), host, age, host_mac(host), iface.name))
    lines = ["Protocol  Address          Age (min)  Hardware Addr   Type   Interface"]
    for _key, ip, age, mac, name in sorted(rows):
        lines.append(f"Internet  {_pad(ip, 17)}{age.rjust(9)}   {mac}  ARPA   {name}")
    return "\n".join(lines)


def show_users(line: str, user: str, src_ip: str) -> str:
    number = 2 + int(line[3:]) if line.startswith("vty") and line[3:].isdigit() else 0
    name = f"{line[:3]} {line[3:]}" if line[3:].isdigit() else line
    return "\n".join(
        [
            "    Line       User       Host(s)              Idle       Location",
            f"*{str(number).rjust(3)} {_pad(name, 10)}{_pad(user, 11)}{_pad('idle', 21)}00:00:00 {src_ip}",
            "",
            "  Interface    User               Mode         Idle     Peer Address",
            "",
        ]
    )


def boot_log(cfg: Persona) -> list[tuple[datetime, str]]:
    """What the log buffer held before anyone connected: the last boot."""
    start = datetime.fromisoformat(cfg.uptime_start)
    entries: list[tuple[datetime, str]] = [
        (start + timedelta(seconds=41, milliseconds=211), "%SYS-5-RESTART: System restarted --"),
    ]
    for i, iface in enumerate(cfg.interfaces):
        at = start + timedelta(seconds=44 + i, milliseconds=87 * (i + 1))
        if iface.shutdown:
            entries.append((at, f"%LINK-5-CHANGED: Interface {iface.name}, changed state to administratively down"))
        else:
            entries.append((at, f"%LINK-3-UPDOWN: Interface {iface.name}, changed state to up"))
            entries.append(
                (
                    at + timedelta(seconds=1),
                    f"%LINEPROTO-5-UPDOWN: Line protocol on Interface {iface.name}, changed state to up",
                )
            )
    return entries


def show_logging(entries: list[tuple[datetime, str]]) -> str:
    n = len(entries)
    return "\n".join(
        [
            "Syslog logging: enabled (0 messages dropped, 0 messages rate-limited, 0 flushes, 0 overruns, "
            "xml disabled, filtering disabled)",
            "",
            "No Active Message Discriminator.",
            "",
            "",
            "No Inactive Message Discriminator.",
            "",
            "",
            f"    Console logging: level debugging, {n} messages logged, xml disabled,",
            "                     filtering disabled",
            "    Monitor logging: level debugging, 0 messages logged, xml disabled,",
            "                     filtering disabled",
            f"    Buffer logging:  level debugging, {n} messages logged, xml disabled,",
            "                    filtering disabled",
            "    Exception Logging: size (4096 bytes)",
            "    Count and timestamp logging messages: disabled",
            "    Persistent logging: disabled",
            "",
            "No active filter modules.",
            "",
            f"    Trap logging: level informational, {n} message lines logged",
            "        Logging Source-Interface:       VRF Name:",
            "",
            "Log Buffer (8192 bytes):",
            "",
            *(f"{log_time(ts)}: {text}" for ts, text in entries),
        ]
    )


def show_history(commands: list[str]) -> str:
    return "\n".join(f"  {c}" for c in commands)


