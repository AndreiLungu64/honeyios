"""Real SSH and Telnet sessions against an in-process sensor (ported from the TS e2e test)."""

import asyncio
import json
import socket
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import asyncssh
import pytest

from honeyios.ios_emulator import apply_traps, build_traps, default_persona
from honeyios.ios_emulator.traps import TrapTokens
from honeyios.sensor.auth import AuthPolicy
from honeyios.sensor.config import Limits
from honeyios.sensor.events import EventSink
from honeyios.sensor.session import Session, SessionOptions
from honeyios.sensor.ssh_server import SessionBase, start_ssh_server
from honeyios.sensor.telnet_server import start_telnet_server

TOKENS = TrapTokens(banner="beef", version="cafe", credential="Bk!123456")
TRAPS = build_traps(TOKENS)
PERSONA = apply_traps(default_persona(), TRAPS)


@dataclass
class Sensor:
    ssh_port: int
    telnet_port: int
    events_file: Path

    def events(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.events_file.read_text(encoding="utf-8").splitlines()]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
async def sensor(tmp_path: Path) -> AsyncIterator[Sensor]:
    events_file = tmp_path / "events.jsonl"
    sink = EventSink(events_file, None)

    def create_session(base: SessionBase) -> Session:
        return Session(
            SessionOptions(
                sensor_id="test", region="test", protocol=base.protocol,  # type: ignore[arg-type]
                src_ip=base.src_ip, src_port=base.src_port, client_version=base.client_version,
                persona=PERSONA, traps=TRAPS, sink=sink, auth=AuthPolicy(3), login_prompt=base.login_prompt,
                limits=Limits(idle_ms=10_000, max_duration_ms=30_000, max_commands=100),
            )
        )

    key = asyncssh.generate_private_key("ssh-rsa", key_size=2048)
    ssh_port, telnet_port = _free_port(), _free_port()
    ssh = await start_ssh_server(ssh_port, key, create_session)
    telnet = await start_telnet_server(telnet_port, create_session)
    yield Sensor(ssh_port, telnet_port, events_file)
    ssh.close()
    telnet.close()


async def wait_for(get: Callable[[], str], text: str, within_s: float = 5) -> None:
    deadline = asyncio.get_running_loop().time() + within_s
    while text not in get():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError(f'timeout waiting for "{text}" in:\n{get()}')
        await asyncio.sleep(0.02)


async def test_ssh_records_logins_commands_and_a_trap_hit(sensor: Sensor) -> None:
    screen = ""
    async with asyncssh.connect(
        "127.0.0.1", sensor.ssh_port, username="admin", password="admin", known_hosts=None
    ) as conn:
        process = await conn.create_process(term_type="xterm")

        async def pump() -> None:
            nonlocal screen
            while True:
                data = await process.stdout.read(4096)
                if not data:
                    return
                screen += data

        reader = asyncio.ensure_future(pump())
        await wait_for(lambda: screen, "EDGE-FW-01>")
        process.stdin.write("show ip interface brief\r")
        await wait_for(lambda: screen, "GigabitEthernet0/1")
        process.stdin.write("verify session beef\r")
        await wait_for(lambda: screen, "Session verified.")
        process.stdin.write("exit\r")
        await asyncio.wait_for(reader, 5)

    assert "verify session beef" in screen
    await asyncio.sleep(0.1)
    events = sensor.events()
    types = [e["type"] for e in events]
    assert "session_start" in types
    assert any(e["type"] == "auth_attempt" and e["accepted"] for e in events)
    assert any(e["type"] == "command" and e["input"] == "show ip interface brief" for e in events)
    assert any(e["type"] == "trap_hit" and e["trapId"] == "banner-verify-session" for e in events)
    assert "session_end" in types
    # The client sent each command as one whole line, after the prompt appeared.
    for c in (e for e in events if e["type"] == "command"):
        assert c["keystrokes"]["chunks"] == 1
        assert c["thinkMs"] is not None and c["thinkMs"] >= 0
    start = next(e for e in events if e["type"] == "session_start")
    assert start["clientVersion"].startswith("SSH-2.0-")


async def test_ssh_keystrokes_reach_the_session_one_by_one_and_are_echoed_once(sensor: Sensor) -> None:
    screen = ""
    async with asyncssh.connect(
        "127.0.0.1", sensor.ssh_port, username="admin", password="admin", known_hosts=None
    ) as conn:
        process = await conn.create_process(term_type="xterm")

        async def pump() -> None:
            nonlocal screen
            while data := await process.stdout.read(4096):
                screen += data

        reader = asyncio.ensure_future(pump())
        await wait_for(lambda: screen, "EDGE-FW-01>")
        for ch in "show clockk":
            process.stdin.write(ch)
            await asyncio.sleep(0.03)
        process.stdin.write("\x7f")
        await asyncio.sleep(0.03)
        process.stdin.write("\r")
        await wait_for(lambda: screen, " UTC ")
        process.stdin.write("exit\r")
        await asyncio.wait_for(reader, 5)

    assert screen.count("show clock") == 1
    await asyncio.sleep(0.1)
    typed = next(e for e in sensor.events() if e["type"] == "command" and e["input"] == "show clock")
    assert typed["keystrokes"]["chunks"] == len("show clockk")
    assert typed["keystrokes"]["backspaces"] == 1
    assert typed["keystrokes"]["medianInterKeyMs"] is not None


async def test_ssh_server_announces_itself_as_cisco(sensor: Sensor) -> None:
    reader, writer = await asyncio.open_connection("127.0.0.1", sensor.ssh_port)
    banner = await asyncio.wait_for(reader.readline(), 5)
    writer.close()
    assert banner.decode().strip() == "SSH-2.0-Cisco-1.25"


async def test_telnet_shows_ios_login_rejects_then_accepts_and_runs_commands(sensor: Sensor) -> None:
    reader, writer = await asyncio.open_connection("127.0.0.1", sensor.telnet_port)
    screen = ""

    async def pump() -> None:
        nonlocal screen
        while data := await reader.read(4096):
            screen += data.decode("latin1")

    task = asyncio.ensure_future(pump())

    async def send(line: str) -> None:
        writer.write(f"{line}\r\n".encode())
        await writer.drain()

    await wait_for(lambda: screen, "Username: ")
    await send("root")
    await wait_for(lambda: screen, "Password: ")
    await send("toor")
    await wait_for(lambda: screen, "% Login invalid")
    await send("cisco")
    await wait_for(lambda: screen.split("% Login invalid")[1] if "% Login invalid" in screen else "", "Password: ")
    await send("cisco")
    await wait_for(lambda: screen, "EDGE-FW-01>")
    await send("enable")
    await wait_for(lambda: screen.split("EDGE-FW-01>")[-1], "Password: ")
    await send("x")
    await wait_for(lambda: screen, "EDGE-FW-01#")
    await send("sh run")
    await wait_for(lambda: screen, "Current configuration")
    await send("exit")
    await asyncio.wait_for(task, 5)

    assert "User Access Verification" in screen
    assert "toor" not in screen  # password is not echoed
    events = sensor.events()
    telnet_start = next(e for e in events if e["type"] == "session_start" and e["protocol"] == "telnet")
    mine = [e for e in events if e["sessionId"] == telnet_start["sessionId"]]
    assert [e["accepted"] for e in mine if e["type"] == "auth_attempt"] == [False, True]
    assert any(e["type"] == "command" and e["input"] == "sh run" and e["mode"] == "privileged" for e in mine)
