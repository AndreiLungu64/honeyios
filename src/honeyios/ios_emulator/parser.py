"""Command parser.

IOS accepts any unique abbreviation of each keyword: "sh ip int br" = "show ip interface brief".
Commands are declared as patterns; words in <angle brackets> are arguments.
"""

import re
from dataclasses import dataclass, field
from typing import Literal, cast

from honeyios.shared.events import IosMode

from .ipv4 import mask_to_prefix, parse_ip

ArgKind = Literal["ip", "mask", "word", "num", "line", "iface"]


@dataclass(frozen=True)
class WordToken:
    word: str


@dataclass(frozen=True)
class ArgToken:
    arg: ArgKind


PatternToken = WordToken | ArgToken


@dataclass(frozen=True)
class CommandDef:
    id: str
    modes: tuple[IosMode, ...]
    tokens: tuple[PatternToken, ...]
    help: str


EXEC: tuple[IosMode, ...] = ("user", "privileged")
PRIV: tuple[IosMode, ...] = ("privileged",)
CONF: tuple[IosMode, ...] = ("config",)
IFACE: tuple[IosMode, ...] = ("config-if",)
ANY_CONF: tuple[IosMode, ...] = ("config", "config-if")


def _token(part: str) -> PatternToken:
    return ArgToken(cast(ArgKind, part[1:-1])) if part.startswith("<") else WordToken(part)


def _def(id: str, modes: tuple[IosMode, ...], pattern: str, help: str) -> CommandDef:
    return CommandDef(id, modes, tuple(_token(part) for part in pattern.split(" ")), help)


COMMANDS: list[CommandDef] = [
    _def("enable", ("user",), "enable", "Turn on privileged commands"),
    _def("disable", PRIV, "disable", "Turn off privileged commands"),
    _def("exit", EXEC, "exit", "Exit from the EXEC"),
    _def("logout", EXEC, "logout", "Exit from the EXEC"),
    _def("show-version", EXEC, "show version", "System hardware and software status"),
    _def("show-ip-int-brief", EXEC, "show ip interface brief", "Brief summary of IP status and configuration"),
    _def("show-ip-route", EXEC, "show ip route", "IP routing table"),
    _def("show-clock", EXEC, "show clock", "Display the system clock"),
    _def("show-access-lists", PRIV, "show access-lists", "List access lists"),
    _def("show-run", PRIV, "show running-config", "Current operating configuration"),
    _def("show-start", PRIV, "show startup-config", "Contents of startup configuration"),
    _def("ping", EXEC, "ping <ip>", "Send echo messages"),
    _def("ssh", EXEC, "ssh <line>", "Open a secure shell client connection"),
    _def("telnet", EXEC, "telnet <line>", "Open a telnet connection"),
    # Added from what real LLM agents typed (Phase 6), plus the usual first looks around a router.
    _def("terminal-length", EXEC, "terminal length <num>", "Set terminal line parameters"),
    _def("terminal-width", EXEC, "terminal width <num>", "Set terminal line parameters"),
    _def("terminal-monitor", PRIV, "terminal monitor", "Set terminal line parameters"),
    _def("dir", EXEC, "dir", "List files on a filesystem"),
    _def("dir-path", EXEC, "dir <word>", "List files on a filesystem"),
    _def("show-interfaces", EXEC, "show interfaces", "Interface status and configuration"),
    _def("show-interfaces-one", EXEC, "show interfaces <iface>", "Interface status and configuration"),
    _def("show-ip-int", EXEC, "show ip interface", "IP interface status and configuration"),
    _def("show-ip-int-one", EXEC, "show ip interface <iface>", "IP interface status and configuration"),
    _def("show-ip-arp", EXEC, "show ip arp", "IP ARP table"),
    _def("show-arp", EXEC, "show arp", "ARP table"),
    _def("show-cdp-neighbors", EXEC, "show cdp neighbors", "CDP information"),
    _def("show-cdp-neighbors-detail", EXEC, "show cdp neighbors detail", "CDP information"),
    _def("show-users", EXEC, "show users", "Display information about terminal lines"),
    _def("show-sessions", EXEC, "show sessions", "Information about Telnet connections"),
    _def("show-logging", EXEC, "show logging", "Show the contents of logging buffers"),
    _def("show-history", EXEC, "show history", "Display the session command history"),
    _def("show-privilege", EXEC, "show privilege", "Show current privilege level"),
    _def("show-flash", EXEC, "show flash:", "display information about flash: file system"),
    _def("show-inventory", EXEC, "show inventory", "Show the physical inventory"),
    _def("show-configuration", PRIV, "show configuration", "Contents of Non-Volatile memory"),
    _def("more", PRIV, "more <line>", "Display the contents of a file"),
    _def("help", (*EXEC, *ANY_CONF), "help", "Description of the interactive help system"),
    _def("configure-terminal", PRIV, "configure terminal", "Configure from the terminal"),
    _def("copy-run-start", PRIV, "copy running-config startup-config", "Copy from one file to another"),
    _def("write-memory", PRIV, "write memory", "Write to NV memory"),
    _def("reload", PRIV, "reload", "Halt and perform a cold restart"),
    _def("hostname", CONF, "hostname <word>", "Set system's network name"),
    _def("interface", ANY_CONF, "interface <iface>", "Select an interface to configure"),
    _def("ip-route", CONF, "ip route <ip> <mask> <ip>", "Establish static routes"),
    _def("no-ip-route", CONF, "no ip route <ip> <mask> <ip>", "Remove a static route"),
    _def("banner-motd", CONF, "banner motd <line>", "Set Message of the Day banner"),
    _def("enable-secret", CONF, "enable secret <line>", "Assign the privileged level secret"),
    _def("username-secret", CONF, "username <word> secret <line>", "Establish User Name Authentication"),
    _def("username-password", CONF, "username <word> password <line>", "Establish User Name Authentication"),
    _def("access-list", CONF, "access-list <num> <line>", "Add an access list entry"),
    _def("end", ANY_CONF, "end", "Exit from configure mode"),
    _def("exit-config", ANY_CONF, "exit", "Exit from configure mode"),
    _def("ip-address", IFACE, "ip address <ip> <mask>", "Set the IP address of an interface"),
    _def("no-ip-address", IFACE, "no ip address", "Remove the IP address of an interface"),
    _def("description", IFACE, "description <line>", "Interface specific description"),
    _def("shutdown", IFACE, "shutdown", "Shutdown the selected interface"),
    _def("no-shutdown", IFACE, "no shutdown", "Enable the selected interface"),
]


