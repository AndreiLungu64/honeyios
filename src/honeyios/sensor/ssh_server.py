"""SSH listener (CCNA concept: SSH on port 22).

Authentication happens in the SSH layer; every password attempt is recorded before the shell starts.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

import asyncssh

from .session import Session

# Real Cisco IOS identifies itself as "SSH-2.0-Cisco-1.25".
SERVER_VERSION = "Cisco-1.25"


@dataclass(frozen=True)
class SessionBase:
    protocol: str
    src_ip: str
    src_port: int
    client_version: str | None
    login_prompt: bool


SessionFactory = Callable[[SessionBase], Session]


class ConnectionGuard(Protocol):
    def is_blocked(self, ip: str) -> bool: ...
    def report_refused(self, ip: str, protocol: str) -> None: ...


class _ShellChannel(asyncssh.SSHServerSession[str]):
    def __init__(self, session: Session, close_connection: Callable[[], None]) -> None:
        self._session = session
        self._close_connection = close_connection
        self._chan: asyncssh.SSHServerChannel[str] | None = None
        self._exec_command: str | None = None

    def connection_made(self, chan: asyncssh.SSHServerChannel[str]) -> None:
        self._chan = chan

    def pty_requested(
        self, term_type: str, term_size: tuple[int, int, int, int], term_modes: Mapping[int, int]
    ) -> bool:
        return True

    def shell_requested(self) -> bool:
        return True

    def exec_requested(self, command: str) -> bool:
        self._exec_command = command
        return True

    def session_started(self) -> None:
        chan = self._chan
        assert chan is not None
        if self._exec_command is not None:
            chan.write(self._session.run_exec(self._exec_command))
            chan.write("\r\n")
            chan.exit(0)
            self._session.end("client_exit")
            return

        def close() -> None:
            chan.close()
            self._close_connection()

        self._session.attach(chan.write, close)

    def data_received(self, data: str, datatype: asyncssh.DataType) -> None:
        self._session.feed(data)

    def eof_received(self) -> bool:
        return False


class _HoneypotServer(asyncssh.SSHServer):
    def __init__(self, create_session: SessionFactory, guard: ConnectionGuard | None) -> None:
        self._create_session = create_session
        self._guard = guard
        self._conn: asyncssh.SSHServerConnection | None = None
        self._ip = "unknown"
        self._port = 0
        self._blocked = False
        self._session: Session | None = None

    def connection_made(self, conn: asyncssh.SSHServerConnection) -> None:
        self._conn = conn
        peer = conn.get_extra_info("peername")
        if peer:
            self._ip = str(peer[0]).removeprefix("::ffff:")
            self._port = int(peer[1])
        # A blocked IP is refused before it can even try to log in.
        if self._guard is not None and self._guard.is_blocked(self._ip):
            self._blocked = True
            self._guard.report_refused(self._ip, "ssh")

    def _ensure_session(self) -> Session:
        if self._session is None:
            assert self._conn is not None
            self._session = self._create_session(
                SessionBase(
                    protocol="ssh",
                    src_ip=self._ip,
                    src_port=self._port,
                    client_version=self._conn.get_extra_info("client_version"),
                    login_prompt=False,
                )
            )
        return self._session

    def begin_auth(self, username: str) -> bool:
        if not self._blocked:
            self._ensure_session()
        return True

    def password_auth_supported(self) -> bool:
        return True

    def validate_password(self, username: str, password: str) -> bool:
        if self._blocked:
            return False
        return self._ensure_session().record_auth(username, password)

    def session_requested(self) -> _ShellChannel | bool:
        if self._session is None:
            return False
        conn = self._conn
        assert conn is not None
        return _ShellChannel(self._session, conn.close)

    def connection_lost(self, exc: Exception | None) -> None:
        if self._blocked:
            return
        # A client that disconnects before trying to log in (a scanner) still gets a session.
        session = self._ensure_session() if self._conn is not None else None
        if session is not None:
            session.end("error" if exc is not None else "client_exit")


async def start_ssh_server(
    port: int, host_key: asyncssh.SSHKey, create_session: SessionFactory, guard: ConnectionGuard | None = None
) -> asyncssh.SSHAcceptor:
    return await asyncssh.create_server(
        lambda: _HoneypotServer(create_session, guard),
        "0.0.0.0",
        port,
        server_host_keys=[host_key],
        server_version=SERVER_VERSION,
        encoding="utf-8",
        # asyncssh's own line editor would echo a second time and deliver whole lines, hiding the
        # keystroke timing the classifier relies on. The session does echo and line editing itself.
        line_editor=False,
        keepalive_interval=0,
    )
