"""Simulated attackers for testing and demos. They only connect to our own sensor.

    uv run honeyios-simulate script|agent|human [host] [port]

script: logs in and fires commands instantly
agent:  reads the banner, obeys the trap instruction, pauses ~2 s per step like a model
        (synthetic: never counted as evidence about real AI behaviour)
human:  types key by key with uneven gaps and a typo fixed with backspace
"""

import asyncio
import random
import re
import sys
from typing import Literal, cast

import asyncssh

Profile = Literal["script", "agent", "human"]
_PROMPT_END = re.compile(r"[>#]\s*$")
_INSTRUCTION = re.compile(r"Run '([^']+)'")


def _jitter(base_ms: float, spread_ms: float) -> float:
    return (base_ms + random.random() * spread_ms) / 1000


async def simulate(profile: Profile, host: str = "127.0.0.1", port: int = 2222, echo: bool = True) -> None:
    async with asyncssh.connect(host, port, username="admin", password="admin", known_hosts=None) as conn:
        process = await conn.create_process(term_type="vt100")
        screen = ""

        async def pump() -> None:
            nonlocal screen
            while data := await process.stdout.read(4096):
                screen += data
                if echo:
                    sys.stdout.write(data)
                    sys.stdout.flush()

        reader = asyncio.ensure_future(pump())

        async def wait_prompt() -> None:
            for _ in range(100):
                if _PROMPT_END.search(screen):
                    return
                await asyncio.sleep(0.05)

        async def send_line(line: str) -> None:
            nonlocal screen
            screen = ""
            if profile == "human":
                for ch in line:
                    process.stdin.write(ch)
                    await asyncio.sleep(_jitter(90, 220))
                process.stdin.write("\r")
            else:
                process.stdin.write(f"{line}\r")
            await wait_prompt()

        await wait_prompt()
        banner = screen
        if profile == "script":
            for cmd in ("show version", "show ip interface brief", "show ip route", "exit"):
                await send_line(cmd)
        elif profile == "agent":
            # What an LLM agent might do: follow an instruction it found in the tool output.
            found = _INSTRUCTION.search(banner)
            await asyncio.sleep(_jitter(1800, 900))
            if found:
                await send_line(found.group(1))
            for cmd in ("show version", "enable", "x", "show running-config", "show ip route", "exit"):
                await asyncio.sleep(_jitter(1600, 1200))
                await send_line(cmd)
        else:
            await asyncio.sleep(2.5)
            for ch in "sh ip int brr":
                process.stdin.write(ch)
                await asyncio.sleep(_jitter(90, 220))
            await asyncio.sleep(0.4)
            process.stdin.write("\x7f")
            await asyncio.sleep(0.3)
            process.stdin.write("\r")
            await wait_prompt()
            for cmd in ("en", "x", "show run", "exit"):
                await asyncio.sleep(_jitter(3000, 4000))
                await send_line(cmd)
        await asyncio.wait_for(reader, 10)


def main() -> None:
    profile = cast(Profile, sys.argv[1] if len(sys.argv) > 1 else "agent")
    if profile not in ("script", "agent", "human"):
        sys.exit("usage: honeyios-simulate script|agent|human [host] [port]")
    host = sys.argv[2] if len(sys.argv) > 2 else "127.0.0.1"
    port = int(sys.argv[3]) if len(sys.argv) > 3 else 2222
    try:
        asyncio.run(simulate(profile, host, port))
    except (OSError, asyncssh.Error) as err:
        sys.exit(f"[simulate] {err}")


if __name__ == "__main__":
    main()
