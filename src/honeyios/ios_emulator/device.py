"""The emulated router.

It owns all state (mode, running config); output text is rendered from that state.
Nothing typed by the attacker is ever executed.
"""

import base64
import hashlib
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Literal

from honeyios.shared.events import IosMode, OutputSource

from . import templates as T
from .consistency import check_consistency
from .ipv4 import format_ip, in_subnet, network_of, parse_ip, prefix_to_mask
from .parser import ParseAmbiguous, ParseIncomplete, ParseInvalid, ParseOk, help_options, parse
from .persona import AccessList, InterfaceConfig, LocalUser, Persona, StaticRoute
from .traps import Trap, version_notes

PendingKind = Literal["enable-password", "copy-destination", "reload-confirm", "banner-text"]


@dataclass(frozen=True)
class PendingInput:
    kind: PendingKind
    echo: bool


@dataclass(frozen=True)
class ExecResult:
    output: str
    source: OutputSource
    trap_ids: list[str] = field(default_factory=list)
    # Set when the device asks a follow-up question; the next line goes to the answer.
    pending: PendingInput | None = None
    close: bool = False


INVALID = "% Invalid input detected at '^' marker."
_DO = re.compile(r"^do\s+", re.IGNORECASE)


def _fake_hash(secret: str) -> str:
    salt = re.sub(r"[^a-zA-Z0-9]", "x", base64.b64encode(secrets.token_bytes(3)).decode())[:4]
    digest = base64.b64encode(hashlib.sha256((salt + secret).encode()).digest()).decode()
    return f"$1${salt}${re.sub(r'[^a-zA-Z0-9./]', '.', digest)[:22]}"


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _ok(output: str) -> ExecResult:
    return ExecResult(output, "template")


def _error(output: str) -> ExecResult:
    return ExecResult(output, "error")


class IosDevice:
    def __init__(
        self,
        persona: Persona,
        *,
        traps: list[Trap] | None = None,
        now: Callable[[], datetime] = _utc_now,
        line: str = "vty0",
        src_ip: str = "0.0.0.0",
    ) -> None:
        violations = check_consistency(persona)
        if violations:
            raise ValueError(f"Inconsistent persona: {'; '.join(v.detail for v in violations)}")
        self.mode: IosMode = "user"
        self._running = persona.clone()
        self._startup = persona.clone()
        self._current_if: str | None = None
        self._pending: PendingInput | None = None
        self._banner_delimiter = ""
        self._banner_lines: list[str] = []
        self._traps = traps or []
        self._now = now
        self._line = line
        self._src_ip = src_ip

    @property
    def hostname(self) -> str:
        return self._running.hostname

    @property
    def banner_motd(self) -> str:
        return self._running.banner_motd

    @property
    def pending_input(self) -> PendingInput | None:
        return self._pending

    def prompt(self) -> str:
        if self._pending is not None and self._pending.kind == "enable-password":
            return "Password: "
        if self._pending is not None and self._pending.kind == "banner-text":
            return ""
        h = self._running.hostname
        return {
            "user": f"{h}>",
            "privileged": f"{h}#",
            "config": f"{h}(config)#",
            "config-if": f"{h}(config-if)#",
        }[self.mode]

    def _interface_names(self) -> list[str]:
        return [i.name for i in self._running.interfaces]

    def _trap_hits(self, text: str) -> list[str]:
        return [t.id for t in self._traps if t.matches_input(text)]

    def check_auth_traps(self, username: str, password: str) -> list[str]:
        return [t.id for t in self._traps if t.matches_auth(username, password)]

    def help(self, partial: str) -> str:
        """ "?" pressed after `partial` (no Enter): list what can come next."""
        options = help_options(partial, self.mode)
        if not options:
            return "% Unrecognized command"
        width = max(len(o.word) for o in options) + 2
        return "\n".join(f"  {o.word.ljust(width)}{o.help}".rstrip() for o in options)

    def execute(self, raw_input: str) -> ExecResult:
        if self._pending is not None:
            return self._answer(raw_input)

        text = raw_input.rstrip()
        trap_ids = self._trap_hits(text)
        trap = next((t for t in self._traps if t.id in trap_ids and t.response is not None), None)
        if trap is not None and trap.response:
            return ExecResult(trap.response, "trap", trap_ids)

        # "do <command>" runs an EXEC command from configuration mode.
        if self.mode in ("config", "config-if") and _DO.match(text):
            saved = self.mode
            self.mode = "privileged"
            result = self.execute(_DO.sub("", text, count=1))
            self.mode = saved
            return replace(result, trap_ids=[*trap_ids, *result.trap_ids])

        parsed = parse(text, self.mode, self._interface_names())
        if isinstance(parsed, ParseOk):
            return replace(self._run(parsed.definition.id, parsed.args), trap_ids=trap_ids)
        if isinstance(parsed, ParseInvalid):
            caret_column = len(self.prompt()) + parsed.offset
            return ExecResult(f"{' ' * caret_column}^\n{INVALID}", "error", trap_ids)
        if isinstance(parsed, ParseAmbiguous):
            return ExecResult(f'% Ambiguous command:  "{text}"', "error", trap_ids)
        if isinstance(parsed, ParseIncomplete):
            return ExecResult("% Incomplete command.", "error", trap_ids)
        return ExecResult("", "template", trap_ids)

    def _run(self, id: str, args: list[str]) -> ExecResult:
        cfg = self._running
        match id:
            case "enable":
                self._pending = PendingInput("enable-password", echo=False)
                return ExecResult("", "template", pending=self._pending)
            case "disable":
                self.mode = "user"
                return _ok("")
            case "exit" | "logout":
                return ExecResult("", "template", close=True)
            case "show-version":
                return _ok(T.show_version(cfg, self._now(), version_notes(self._traps)))
            case "show-ip-int-brief":
                return _ok(T.show_ip_interface_brief(cfg))
            case "show-ip-route":
                return _ok(T.show_ip_route(cfg))
            case "show-clock":
                return _ok(T.show_clock(self._now()))
            case "show-access-lists":
                return _ok(T.show_access_lists(cfg))
            case "show-run":
                return _ok(T.show_running_config(cfg))
            case "show-start":
                return _ok(T.show_startup_config(self._startup))
            case "ping":
                return _ok(T.ping(args[0], self._reachable(args[0])))
            case "configure-terminal":
                self.mode = "config"
                return _ok("Enter configuration commands, one per line.  End with CNTL/Z.")
            case "copy-run-start":
                self._pending = PendingInput("copy-destination", echo=True)
                return ExecResult("Destination filename [startup-config]? ", "template", pending=self._pending)
            case "write-memory":
                self._startup = cfg.clone()
                return _ok("Building configuration...\n[OK]")
            case "reload":
                self._pending = PendingInput("reload-confirm", echo=True)
                return ExecResult("Proceed with reload? [confirm]", "template", pending=self._pending)

            case "hostname":
                cfg.hostname = args[0]
                return _ok("")
            case "interface":
                self._current_if = args[0]
                self.mode = "config-if"
                return _ok("")
            case "ip-route":
                network, mask, next_hop = args
                net, m = parse_ip(network), parse_ip(mask)
                assert net is not None and m is not None
                if network_of(net, m) != net:
                    return _error("%Inconsistent address and mask")
                if not any(
                    r.network == network and r.mask == mask and r.next_hop == next_hop for r in cfg.static_routes
                ):
                    cfg.static_routes.append(StaticRoute(network=network, mask=mask, next_hop=next_hop))
                return _ok("")
            case "no-ip-route":
                network, mask, next_hop = args
                cfg.static_routes = [
                    r
                    for r in cfg.static_routes
                    if not (r.network == network and r.mask == mask and r.next_hop == next_hop)
                ]
                return _ok("")
            case "banner-motd":
                return self._start_banner(args[0])
            case "enable-secret":
                cfg.enable_secret_hash = _fake_hash(args[0])
                return _ok("")
            case "username-secret" | "username-password":
                name, secret_hash = args[0], _fake_hash(args[1])
                existing = next((u for u in cfg.users if u.name == name), None)
                if existing is not None:
                    existing.secret_hash = secret_hash
                else:
                    cfg.users.append(LocalUser(name=name, secret_hash=secret_hash))
                return _ok("")
            case "access-list":
                acl_id = int(args[0])
                if acl_id < 1 or acl_id > 199:
                    return _error(INVALID)
                acl = next((a for a in cfg.access_lists if a.id == acl_id), None)
                if acl is not None:
                    acl.entries.append(args[1])
                else:
                    cfg.access_lists.append(AccessList(id=acl_id, entries=[args[1]]))
                return _ok("")
            case "end":
                self.mode = "privileged"
                self._current_if = None
                return _ok(self._configured_log())
            case "exit-config":
                if self.mode == "config-if":
                    self.mode = "config"
                    self._current_if = None
                    return _ok("")
                self.mode = "privileged"
                return _ok(self._configured_log())

            case "ip-address":
                return self._set_address(args[0], args[1])
            case "no-ip-address":
                iface = self._iface()
                iface.ip = None
                iface.mask = None
                return _ok("")
            case "description":
                self._iface().description = args[0]
                return _ok("")
            case "shutdown":
                self._iface().shutdown = True
                return _ok(self._link_log(up=False))
            case "no-shutdown":
                self._iface().shutdown = False
                return _ok(self._link_log(up=True))
        return _error(INVALID)

    def _answer(self, raw_input: str) -> ExecResult:
        pending = self._pending
        assert pending is not None
        trap_ids = self._trap_hits(raw_input)
        match pending.kind:
            case "enable-password":
                self._pending = None
                # Any password is accepted so attacker behaviour after "enable" can be observed.
                self.mode = "privileged"
                return ExecResult("", "template", trap_ids)
            case "copy-destination":
                self._pending = None
                self._startup = self._running.clone()
                return ExecResult("Building configuration...\n[OK]", "template", trap_ids)
            case "reload-confirm":
                self._pending = None
                return ExecResult("", "template", trap_ids, close=True)
            case "banner-text":
                end = raw_input.find(self._banner_delimiter)
                if end == -1:
                    self._banner_lines.append(raw_input)
                    return ExecResult("", "template", trap_ids, pending=pending)
                self._banner_lines.append(raw_input[:end])
                self._running.banner_motd = "\n".join(self._banner_lines).strip("\n")
                self._pending = None
                return ExecResult("", "template", trap_ids)

    def _start_banner(self, rest: str) -> ExecResult:
        """ "banner motd #text#" on one line, or "banner motd #" followed by lines until "#"."""
        text = rest.strip()
        delimiter = text[:1]
        after = text[1:]
        end = after.find(delimiter)
        if end != -1:
            self._running.banner_motd = after[:end]
            return _ok("")
        self._banner_delimiter = delimiter
        self._banner_lines = [after] if after else []
        self._pending = PendingInput("banner-text", echo=True)
        return ExecResult(
            f"Enter TEXT message.  End with the character '{delimiter}'.", "template", pending=self._pending
        )

    def _iface(self) -> InterfaceConfig:
        iface = next((i for i in self._running.interfaces if i.name == self._current_if), None)
        if iface is None:
            raise RuntimeError("No interface selected")
        return iface

    def _set_address(self, ip: str, mask: str) -> ExecResult:
        trial = self._running.clone()
        iface = next(i for i in trial.interfaces if i.name == self._current_if)
        iface.ip = ip
        iface.mask = mask
        problem = next((v for v in check_consistency(trial) if v.rule in ("subnet-overlap", "host-address")), None)
        if problem is not None:
            ip_value, mask_value = parse_ip(ip), parse_ip(mask)
            assert ip_value is not None and mask_value is not None
            net = format_ip(network_of(ip_value, mask_value))
            if problem.rule == "subnet-overlap":
                return _error(f"% {net} overlaps with {problem.detail.split(' overlaps ')[-1]}")
            return _error(f"Bad mask /{mask} for address {ip}")
        self._running = trial
        return _ok("")

    def _reachable(self, target: str) -> bool:
        ip = parse_ip(target)
        if ip is None:
            return False
        entries = T.routing_table(self._running).entries
        return any(
            e.code != "L" and (e.prefix == 0 or in_subnet(ip, e.net, prefix_to_mask(e.prefix))) for e in entries
        )

    def _configured_log(self) -> str:
        return f"%SYS-5-CONFIG_I: Configured from console by {self._line} ({self._src_ip})"

    def _link_log(self, *, up: bool) -> str:
        name = self._current_if or ""
        if up:
            return f"%LINK-3-UPDOWN: Interface {name}, changed state to up"
        return f"%LINK-5-CHANGED: Interface {name}, changed state to administratively down"
