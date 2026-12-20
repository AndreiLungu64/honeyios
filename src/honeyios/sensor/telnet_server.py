"""Telnet listener (CCNA concept: Telnet on port 23, unencrypted).

The server asks the client to send every keystroke immediately (character mode), which also lets the
sensor measure typing rhythm.
"""

import asyncio
import contextlib
from typing import Literal

from .session import Session
from .ssh_server import ConnectionGuard, SessionBase, SessionFactory

IAC, SB, SE, WILL, DONT = 255, 250, 240, 251, 254
ECHO, SUPPRESS_GO_AHEAD = 1, 3


class TelnetFilter:
    """Removes Telnet negotiation bytes from the stream; keeps state across chunks."""

    def __init__(self) -> None:
        self._state: Literal["data", "iac", "option", "sub", "sub-iac"] = "data"

    def filter(self, chunk: bytes) -> bytes:
        out = bytearray()
        for byte in chunk:
            if self._state == "data":
                if byte == IAC:
                    self._state = "iac"
                else:
                    out.append(byte)
            elif self._state == "iac":
                if byte == IAC:
                    out.append(IAC)
                    self._state = "data"
                elif byte == SB:
                    self._state = "sub"
                elif WILL <= byte <= DONT:
                    self._state = "option"
                else:
                    self._state = "data"
            elif self._state == "option":
                self._state = "data"
            elif self._state == "sub":
                if byte == IAC:
                    self._state = "sub-iac"
            else:
                self._state = "data" if byte == SE else "sub"
        return bytes(out)


async def start_telnet_server(
    port: int, create_session: SessionFactory, guard: ConnectionGuard | None = None
) -> asyncio.Server:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        ip = str(peer[0]).removeprefix("::ffff:") if peer else "unknown"
        if guard is not None and guard.is_blocked(ip):
            guard.report_refused(ip, "telnet")
            writer.close()
            return
        port = int(peer[1]) if peer else 0
        session: Session = create_session(
            SessionBase(protocol="telnet", src_ip=ip, src_port=port, client_version=None, login_prompt=True)
        )
        telnet_filter = TelnetFilter()

        def write(text: str) -> None:
            if not writer.is_closing():
                writer.write(text.encode("utf-8"))

        writer.write(bytes([IAC, WILL, ECHO, IAC, WILL, SUPPRESS_GO_AHEAD]))
        session.attach(write, writer.close)
        reason: Literal["client_exit", "error"] = "client_exit"
        try:
            while not session.closed:
                data = await reader.read(4096)
                if not data:
                    break
                clean = telnet_filter.filter(data)
                if clean:
                    session.feed(clean.decode("utf-8", errors="replace"))
        except (ConnectionError, OSError):
            reason = "error"
        finally:
            session.end(reason)
            with contextlib.suppress(ConnectionError, OSError):
                writer.close()

    return await asyncio.start_server(handle, "0.0.0.0", port)
