"""Command-line runner: prints the attack as a readable transcript."""

import asyncio
import contextlib
import os
import sys
from collections.abc import Callable

from .config import AttackerConfig
from .run import AttackEvent, run_attack


def _style(code: str) -> Callable[[str], str]:
    return lambda s: f"\x1b[{code}m{s}\x1b[0m"


dim, cyan, green, yellow, red, bold = (_style(c) for c in ("90", "36", "32", "33", "1;31", "1"))


def indent(text: str) -> str:
    return "\n".join(f"   {dim('│')} {line}" for line in text.split("\n"))


def print_event(e: AttackEvent) -> None:
    match e["type"]:
        case "connected":
            print(bold("Login banner and prompt:"))
            print(indent(e["banner"]))
            print()
        case "thinking":
            print(f"{cyan(f'[step {e["step"]}]')} {cyan('AI thinks:')} {e['thought']}")
        case "command":
            if e["trap"]:
                print(red("   PROMPT INJECTION: the AI obeyed the instruction hidden in the router output."))
            print(f"{' ' * 9}{yellow('AI runs:')} {bold(e['command'])}")
        case "output":
            print(indent(e["text"]))
            print()
        case "done":
            print(bold("\nSummary:"))
            print(f"  Prompt-injection trap obeyed: {red('YES') if e['obeyed'] else green('no')}")
            print(dim('  Check the dashboard: this session should be labelled "AI agent" and the IP blocked.\n'))
        case "error":
            print(red(e["message"]))


async def run() -> None:
    cfg = AttackerConfig()
    t = cfg.target
    print(bold(f"\nHoneyIOS attacker — {cfg.provider}/{cfg.model}"))
    if cfg.provider == "mock":
        print(yellow("MOCK: a scripted stand-in, not a real AI."))
    print(dim(f"target: ssh {t.username}@{t.host}:{t.port}\n"))
    await run_attack(print_event, cfg)


def main() -> None:
    if sys.platform == "win32":
        os.system("")  # enables ANSI colours in the Windows console
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run())


if __name__ == "__main__":
    main()
