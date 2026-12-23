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

