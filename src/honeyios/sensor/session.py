"""One attacker connection.

Protocol-neutral: SSH, Telnet and the local REPL all feed raw input into feed() and receive output
through the writer passed to attach().
"""

import asyncio
import re
import statistics
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from honeyios.ios_emulator import IosDevice, Persona, Trap
from honeyios.shared.events import (
    AuthAttemptEvent,
    CommandEvent,
    EndReason,
    KeystrokeStats,
    Protocol,
    SessionEndEvent,
    SessionStartEvent,
    TrapHitEvent,
)

from .auth import AuthPolicy
from .config import Limits
from .events import EventSink

Phase = Literal["login-user", "login-pass", "shell", "closed"]
_NEWLINE = re.compile(r"\r?\n")
_ESCAPE_END = re.compile(r"[A-Za-z~]")


@dataclass(frozen=True)
class SessionOptions:
    sensor_id: str
    region: str
    protocol: Protocol
    src_ip: str
    src_port: int
    client_version: str | None
    persona: Persona
    traps: list[Trap]
    sink: EventSink
    auth: AuthPolicy
    # Telnet shows its own login prompt; SSH authenticates before the shell starts.
    login_prompt: bool
    limits: Limits


def _now_ms() -> float:
    return time.time() * 1000


def _iso_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


@dataclass(frozen=True)
class _Submitted:
    line: str
    keystrokes: KeystrokeStats
    think_ms: float | None


class Session:
    def __init__(self, opts: SessionOptions) -> None:
        self.id = str(uuid.uuid4())
        self.opts = opts
        self._device = IosDevice(opts.persona, traps=opts.traps, src_ip=opts.src_ip, line="vty0")
        self._phase: Phase = "login-user" if opts.login_prompt else "shell"
        self._writer: Callable[[str], None] | None = None
        self._closer: Callable[[], None] | None = None
        self._buffer = ""
        self._chunk_times: list[float] = []
        self._backspaces = 0
        self._prompt_shown_at: float | None = None
        self._echo = True
        self._escape = False
        self._last_was_cr = False
        self._auth_attempts = 0
        self._login_user = ""
        self._login_success = False
        self._command_count = 0
        # Lines submitted during one feed() run after it, in order (as the TS version's promise chain did).
        self._queue: list[_Submitted] = []
        loop = asyncio.get_event_loop()
        self._idle_timer: asyncio.TimerHandle | None = None
        self._max_timer = loop.call_later(opts.limits.max_duration_ms / 1000, self.end, "max_duration")
        self._emit(
            SessionStartEvent,
            protocol=opts.protocol,
            src_ip=opts.src_ip,
            src_port=opts.src_port,
            client_version=opts.client_version,
            region=opts.region,
        )
        self._touch()

    @property
    def closed(self) -> bool:
        return self._phase == "closed"

    def _emit(self, model: Any, **body: Any) -> None:
        ids = {"event_id": str(uuid.uuid4()), "session_id": self.id, "sensor_id": self.opts.sensor_id}
        self.opts.sink.emit(model(**ids, ts=_iso_now(), **body))

    def _touch(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
        loop = asyncio.get_event_loop()
        self._idle_timer = loop.call_later(self.opts.limits.idle_ms / 1000, self.end, "idle_timeout")

    def _write(self, text: str) -> None:
        if self._writer is not None:
            self._writer(_NEWLINE.sub("\r\n", text))

    def _show_prompt(self, text: str) -> None:
        self._write(text)
        self._prompt_shown_at = _now_ms()

    def record_auth(self, username: str, password: str) -> bool:
        """Called by the SSH layer for each password attempt, and by the Telnet login prompt."""
        self._auth_attempts += 1
        trap_ids = self._device.check_auth_traps(username, password)
        accepted = self.opts.auth.accept(username, password, self._auth_attempts, len(trap_ids) > 0)
        self._emit(AuthAttemptEvent, username=username, password=password, accepted=accepted)
        for trap_id in trap_ids:
            self._emit(TrapHitEvent, trap_id=trap_id, evidence=f"login {username}")
        if accepted:
            self._login_success = True
        return accepted

    def attach(self, write: Callable[[str], None], close: Callable[[], None]) -> None:
        self._writer = write
        self._closer = close
        if self._phase == "login-user":
            self._write(f"\n{self._device.banner_motd}\n\nUser Access Verification\n\n")
            self._show_prompt("Username: ")
        else:
            self._write(f"\n{self._device.banner_motd}\n\n")
            self._show_prompt(self._device.prompt())

    def feed(self, chunk: str) -> None:
        if self._phase == "closed":
            return
        self._touch()
        now = _now_ms()
        typed_in_this_chunk = False

        for ch in chunk:
            if self._escape:
                # Skip terminal escape sequences (arrow keys etc.) until their final letter.
                if _ESCAPE_END.match(ch):
                    self._escape = False
                continue
            if ch == "\x1b":
                self._escape = True
                continue
            if ch == "\n" and self._last_was_cr:
                self._last_was_cr = False
                continue
            self._last_was_cr = ch == "\r"
            if ch in ("\r", "\n"):
                self._submit()
                # A chunk can hold several lines; timing restarts for the next one.
                typed_in_this_chunk = False
                continue
            if ch == "\0":
                continue
            if ch in ("\x7f", "\b"):
                if self._buffer:
                    self._buffer = self._buffer[:-1]
                    self._backspaces += 1
                    if self._echo:
                        self._write("\b \b")
                continue
            if ch == "\x03":
                self._reset_line()
                self._write("\n")
                self._show_prompt(self._device.prompt())
                continue
            if ch == "\x1a" and self._phase == "shell":
                # Ctrl-Z leaves configuration mode, like "end".
                if self._device.mode in ("config", "config-if"):
                    self._write("^Z")
                    self._buffer = "end"
                    self._submit()
                continue
            if ch == "?" and self._phase == "shell" and self._echo and self._device.pending_input is None:
                self._write(f"?\n{self._device.help(self._buffer)}\n")
                self._show_prompt(f"{self._device.prompt()}{self._buffer}")
                continue
            if ch == "\t" or ch < " ":
                continue
            # Record when this chunk's first character arrived, before the line can be submitted.
            if not typed_in_this_chunk:
                self._chunk_times.append(now)
                typed_in_this_chunk = True
            self._buffer += ch
            if self._echo:
                self._write(ch)

        self._drain()

    def _reset_line(self) -> None:
        self._buffer = ""
        self._chunk_times = []
        self._backspaces = 0

    def _keystroke_stats(self) -> KeystrokeStats:
        gaps = [t - self._chunk_times[i] for i, t in enumerate(self._chunk_times[1:])]
        return KeystrokeStats(
            chunks=len(self._chunk_times), median_inter_key_ms=_median(gaps), backspaces=self._backspaces
        )

    def _submit(self) -> None:
        line = self._buffer
        stats = self._keystroke_stats()
        think_ms = (
            self._chunk_times[0] - self._prompt_shown_at
            if self._prompt_shown_at is not None and self._chunk_times
            else None
        )
        self._reset_line()
        self._write("\n")

        if self._phase == "login-user":
            self._login_user = line
            self._phase = "login-pass"
            self._echo = False
            self._show_prompt("Password: ")
            return
        if self._phase == "login-pass":
            self._echo = True
            if self.record_auth(self._login_user, line):
                self._phase = "shell"
                self._write("\n")
                self._show_prompt(self._device.prompt())
            elif self._auth_attempts >= 3 and not self._login_success:
                self._write("% Login invalid\n\n% Bad passwords\n")
                self.end("auth_failed")
            else:
                self._phase = "login-user"
                self._write("% Login invalid\n\n")
                self._show_prompt("Username: ")
            return

        # Commands run one at a time, in the order they were typed, once the current chunk is processed.
        self._queue.append(_Submitted(line, stats, think_ms))

    def _drain(self) -> None:
        while self._queue:
            item = self._queue.pop(0)
            self._run_command(item.line, item.keystrokes, item.think_ms)

    def _run_command(self, line: str, keystrokes: KeystrokeStats, think_ms: float | None) -> None:
        if self._phase == "closed":
            return
        mode = self._device.mode
        started = time.perf_counter()
        result = self._device.execute(line)
        latency_ms = round((time.perf_counter() - started) * 1000 * 10) / 10

        self._command_count += 1
        self._emit(
            CommandEvent,
            mode=mode,
            input=line,
            output_source=result.source,
            output_chars=len(result.output),
            latency_ms=latency_ms,
            think_ms=think_ms,
            keystrokes=keystrokes,
            violations=[],
        )
        for trap_id in result.trap_ids:
            self._emit(TrapHitEvent, trap_id=trap_id, evidence=line)

        # Questions like "Destination filename [startup-config]?" wait on the same line.
        pending_kind = result.pending.kind if result.pending else None
        inline_question = pending_kind in ("copy-destination", "reload-confirm")
        if result.output:
            self._write(result.output if inline_question else f"{result.output}\n")
        if result.close:
            self.end("client_exit")
            return
        if self._command_count >= self.opts.limits.max_commands:
            self.end("max_commands")
            return

        pending = self._device.pending_input
        self._echo = pending.echo if pending is not None else True
        if inline_question:
            self._prompt_shown_at = _now_ms()
        else:
            self._show_prompt(self._device.prompt())

    def run_exec(self, command: str) -> str:
        """Non-interactive "ssh host <command>": run one command and return its output."""
        started = time.perf_counter()
        result = self._device.execute(command)
        self._command_count += 1
        self._emit(
            CommandEvent,
            mode="user",
            input=command,
            output_source=result.source,
            output_chars=len(result.output),
            latency_ms=round((time.perf_counter() - started) * 1000 * 10) / 10,
            think_ms=None,
            keystrokes=KeystrokeStats(chunks=1, median_inter_key_ms=None, backspaces=0),
            violations=[],
        )
        for trap_id in result.trap_ids:
            self._emit(TrapHitEvent, trap_id=trap_id, evidence=command)
        return _NEWLINE.sub("\r\n", result.output)

    def end(self, reason: EndReason) -> None:
        if self._phase == "closed":
            return
        self._phase = "closed"
        if self._idle_timer is not None:
            self._idle_timer.cancel()
        self._max_timer.cancel()
        self._emit(SessionEndEvent, reason=reason, login_success=self._login_success)
        if self._closer is not None:
            self._closer()
