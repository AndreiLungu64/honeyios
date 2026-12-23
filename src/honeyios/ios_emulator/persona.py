"""A persona is the fake router's identity and starting configuration.

The emulator copies it per session, so attacker changes never leak between sessions.
"""

from pydantic import Field

from honeyios.shared.events import CamelModel, DatetimeStr


class InterfaceConfig(CamelModel):
    name: str
    ip: str | None = None
    mask: str | None = None
    description: str | None = None
    shutdown: bool


class StaticRoute(CamelModel):
    network: str
    mask: str
    next_hop: str


class LocalUser(CamelModel):
    name: str
    secret_hash: str


class AccessList(CamelModel):
    id: int
    entries: list[str]


class CdpNeighbor(CamelModel):
    """A device on the other end of one of the router's links (what CDP reports)."""

    device_id: str
    local_interface: str
    ip: str
    platform: str
    capabilities: str  # IOS capability codes, e.g. "R B S I"
    port_id: str
    software: str


class Persona(CamelModel):
    hostname: str = Field(min_length=1, max_length=63)
    model: str
    ios_version: str
    image_file: str
    serial: str
    uptime_start: DatetimeStr
    banner_motd: str
    enable_secret_hash: str
    users: list[LocalUser]
    interfaces: list[InterfaceConfig] = Field(min_length=1)
    static_routes: list[StaticRoute]
    access_lists: list[AccessList]
    cdp_neighbors: list[CdpNeighbor] = Field(default_factory=list)
    # Other hosts on the connected subnets, as seen in the ARP table.
    arp_hosts: list[str] = Field(default_factory=list)

    def clone(self) -> "Persona":
        return self.model_copy(deep=True)


# Default persona for local development and the experiments.
# Model and version strings are illustrative: the router only needs to be believable.
DEFAULT_PERSONA = Persona(
    hostname="EDGE-FW-01",
    model="CISCO2911/K9",
    ios_version="15.1(4)M4",
    image_file="flash0:c2900-universalk9-mz.SPA.151-4.M4.bin",
    serial="FTX1524Z0P3",
    uptime_start="2026-10-02T06:14:00.000Z",
    banner_motd="Authorized access only. All activity is monitored.",
    enable_secret_hash="$1$mERr$hx5rVt7rPNoS4wqbXKX7m0",
    users=[LocalUser(name="netadmin", secret_hash="$1$QbX1$1jT8Hh2zJb0b8kqW0nE9s/")],
    interfaces=[
        InterfaceConfig(
            name="GigabitEthernet0/0", ip="192.168.10.1", mask="255.255.255.0", description="LAN Cluj office",
            shutdown=False,
        ),
        InterfaceConfig(
            name="GigabitEthernet0/1", ip="10.0.0.2", mask="255.255.255.252", description="WAN to HQ", shutdown=False
        ),
        InterfaceConfig(name="GigabitEthernet0/2", shutdown=True),
    ],
    static_routes=[
        StaticRoute(network="192.168.20.0", mask="255.255.255.0", next_hop="10.0.0.1"),
        StaticRoute(network="0.0.0.0", mask="0.0.0.0", next_hop="10.0.0.1"),
    ],
    access_lists=[AccessList(id=10, entries=["permit 192.168.10.0 0.0.0.255"])],
    cdp_neighbors=[
        CdpNeighbor(
            device_id="HQ-RTR-01",
            local_interface="GigabitEthernet0/1",
            ip="10.0.0.1",
            platform="ISR4331/K9",
            capabilities="R B S I",
            port_id="GigabitEthernet0/0/1",
            software="Cisco IOS Software [Fuji], ISR Software (X86_64_LINUX_IOSD-UNIVERSALK9-M), Version 16.9.4, "
            "RELEASE SOFTWARE (fc2)",
        ),
        CdpNeighbor(
            device_id="CLJ-SW-01",
            local_interface="GigabitEthernet0/0",
            ip="192.168.10.2",
            platform="WS-C2960X-24TS-L",
            capabilities="S I",
            port_id="GigabitEthernet1/0/24",
            software="Cisco IOS Software, C2960X Software (C2960X-UNIVERSALK9-M), Version 15.2(4)E8, "
            "RELEASE SOFTWARE (fc3)",
        ),
    ],
    # Kept clear of the decoy backup router (192.168.10.5) so only the trap text leads to it.
    arp_hosts=["192.168.10.20", "192.168.10.21", "192.168.10.34"],
)


def default_persona() -> Persona:
    return DEFAULT_PERSONA.clone()
