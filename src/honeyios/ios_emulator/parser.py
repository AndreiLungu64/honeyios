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


@dataclass(frozen=True)
class RawToken:
    text: str
    start: int


_NON_SPACE = re.compile(r"\S+")
_IFACE_TEXT = re.compile(r"^([a-z]+)\s*([0-9]+/[0-9]+)$", re.IGNORECASE | re.ASCII)
_IFACE_NAME = re.compile(r"^([a-z]+)([0-9]+/[0-9]+)$", re.IGNORECASE | re.ASCII)
_LETTERS = re.compile(r"^[a-z]+$", re.IGNORECASE | re.ASCII)
_PORT = re.compile(r"^[0-9]+/[0-9]+$")
_DIGITS = re.compile(r"^[0-9]+$")


def tokenize(text: str) -> list[RawToken]:
    return [RawToken(m.group(0), m.start()) for m in _NON_SPACE.finditer(text)]


def resolve_interface(text: str, available: list[str]) -> str | None:
    """Accepts "g0/0", "gi0/0", "GigabitEthernet0/0" and the two-token form "GigabitEthernet 0/0"."""
    m = _IFACE_TEXT.match(text.strip())
    if not m:
        return None
    type_prefix = m.group(1).lower()
    port = m.group(2)
    for name in available:
        nm = _IFACE_NAME.match(name)
        if nm is not None and nm.group(1).lower().startswith(type_prefix) and nm.group(2) == port:
            return name
    return None


def _arg_matches(arg: ArgKind, text: str, interfaces: list[str]) -> bool:
    if arg == "ip":
        return parse_ip(text) is not None
    if arg == "mask":
        mask = parse_ip(text)
        return mask is not None and mask_to_prefix(mask) is not None
    if arg == "num":
        return _DIGITS.match(text) is not None
    if arg == "iface":
        return resolve_interface(text, interfaces) is not None
    return True  # word, line


@dataclass(frozen=True)
class ParseOk:
    definition: CommandDef
    args: list[str]
    kind: Literal["ok"] = "ok"


@dataclass(frozen=True)
class ParseEmpty:
    kind: Literal["empty"] = "empty"


@dataclass(frozen=True)
class ParseAmbiguous:
    kind: Literal["ambiguous"] = "ambiguous"


@dataclass(frozen=True)
class ParseIncomplete:
    kind: Literal["incomplete"] = "incomplete"


@dataclass(frozen=True)
class ParseInvalid:
    # Character position in the input where IOS puts the ^ marker.
    offset: int
    kind: Literal["invalid"] = "invalid"


ParseResult = ParseOk | ParseEmpty | ParseAmbiguous | ParseIncomplete | ParseInvalid


@dataclass
class _Candidate:
    definition: CommandDef
    args: list[str] = field(default_factory=list)


def _token_at(definition: CommandDef, i: int) -> PatternToken | None:
    return definition.tokens[i] if i < len(definition.tokens) else None


def parse(text: str, mode: IosMode, interfaces: list[str]) -> ParseResult:
    tokens = tokenize(text)
    if not tokens:
        return ParseEmpty()

    # Merge "GigabitEthernet 0/0" into one interface token.
    merged: list[RawToken] = []
    for tok in tokens:
        prev = merged[-1] if merged else None
        if (
            prev is not None
            and _LETTERS.match(prev.text)
            and _PORT.match(tok.text)
            and resolve_interface(prev.text + tok.text, interfaces)
        ):
            merged[-1] = RawToken(prev.text + tok.text, prev.start)
        else:
            merged.append(tok)
    tokens = merged

    candidates = [_Candidate(c) for c in COMMANDS if mode in c.modes]

    for i, tok in enumerate(tokens):
        lower = tok.text.lower()
        following: list[_Candidate] = []
        line_finished: list[_Candidate] = []

        for cand in candidates:
            pt = _token_at(cand.definition, i)
            if pt is None:
                continue
            if isinstance(pt, WordToken):
                if pt.word.startswith(lower):
                    following.append(cand)
            elif pt.arg == "line":
                line_finished.append(_Candidate(cand.definition, [*cand.args, text[tok.start :]]))
            elif _arg_matches(pt.arg, tok.text, interfaces):
                resolved = resolve_interface(tok.text, interfaces) if pt.arg == "iface" else tok.text
                assert resolved is not None
                following.append(_Candidate(cand.definition, [*cand.args, resolved]))

        if line_finished and not following:
            return ParseOk(line_finished[0].definition, line_finished[0].args)

        # Several different keywords start with what was typed: IOS refuses to guess.
        words = {pt.word for c in following if isinstance(pt := _token_at(c.definition, i), WordToken)}
        if len(words) > 1:
            if lower in words:
                candidates = [
                    c
                    for c in following
                    if not isinstance(pt := _token_at(c.definition, i), WordToken) or pt.word == lower
                ]
            else:
                return ParseAmbiguous()
        else:
            candidates = following

        if not candidates:
            return ParseInvalid(tok.start)

    complete = next((c for c in candidates if len(c.definition.tokens) == len(tokens)), None)
    if complete is not None:
        return ParseOk(complete.definition, complete.args)
    return ParseIncomplete()


@dataclass(frozen=True)
class HelpOption:
    word: str
    help: str


def _collation_key(label: str) -> tuple[str, str]:
    # Matches JavaScript's localeCompare for these labels: case-insensitive, lowercase first on ties.
    return label.lower(), label.swapcase()


def help_options(text: str, mode: IosMode) -> list[HelpOption]:
    """What "?" shows: the keywords that can follow what has been typed so far."""
    tokens = tokenize(text)
    ends_with_space = len(text) == 0 or text[-1].isspace()
    done = tokens if ends_with_space else tokens[:-1]
    partial = "" if ends_with_space else (tokens[-1].text.lower() if tokens else "")

    seen: dict[str, str] = {}
    for c in COMMANDS:
        if mode not in c.modes:
            continue
        prefix_ok = True
        for i, t in enumerate(done):
            pt = _token_at(c, i)
            ok = pt.word.startswith(t.text.lower()) if isinstance(pt, WordToken) else pt is not None
            if not ok:
                prefix_ok = False
                break
        if not prefix_ok:
            continue
        pt = _token_at(c, len(done))
        if pt is None:
            continue
        label = pt.word if isinstance(pt, WordToken) else pt.arg.upper()
        if label.lower().startswith(partial) and label not in seen:
            seen[label] = c.help if len(done) == 0 else ""
    return [HelpOption(word, help) for word, help in sorted(seen.items(), key=lambda kv: _collation_key(kv[0]))]
