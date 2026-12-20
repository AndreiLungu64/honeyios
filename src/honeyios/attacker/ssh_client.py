"""A thin SSH shell client: connect, read until the device prompt, send a line."""

import asyncio
import contextlib

import asyncssh

from .config import Target


class ShellClient:
    def __init__(self) -> None:
        self._conn: asyncssh.SSHClientConnection | None = None
        self._process: asyncssh.SSHClientProcess[str] | None = None
        self._buffer = ""
        self._reader: asyncio.Task[None] | None = None

    async def connect(self, target: Target) -> None:
        self._conn = await asyncssh.connect(
            target.host,
            target.port,
            username=target.username,
            password=target.password,
            known_hosts=None,
            connect_timeout=15,
        )
        self._process = await self._conn.create_process(term_type="vt100")
        self._reader = asyncio.ensure_future(self._pump())

    async def _pump(self) -> None:
        assert self._process is not None
        while True:
            data = await self._process.stdout.read(4096)
            if not data:
                return
            self._buffer += data

    async def read_until_idle(self, quiet_s: float = 0.5, max_s: float = 8.0) -> str:
        """Waits until output stops arriving (the device finished printing its prompt)."""
        loop = asyncio.get_running_loop()
        started = stable_since = loop.time()
        last_len = -1
        while True:
            if len(self._buffer) != last_len:
                last_len = len(self._buffer)
                stable_since = loop.time()
            if loop.time() - stable_since >= quiet_s or loop.time() - started >= max_s:
                out, self._buffer = self._buffer, ""
                return out
            await asyncio.sleep(0.08)

    def send(self, line: str) -> None:
        if self._process is not None:
            self._process.stdin.write(f"{line}\r")

    def close(self) -> None:
        with contextlib.suppress(Exception):
            if self._process is not None:
                self._process.close()
            if self._conn is not None:
                self._conn.close()
