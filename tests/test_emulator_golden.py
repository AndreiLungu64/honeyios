"""The Python emulator must reproduce the recorded TypeScript behaviour byte for byte.

Golden files were recorded from the original TypeScript implementation (scripts/dump-golden.ts in git
history, commit d682c36) before it was removed.
"""

import json
import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from honeyios.ios_emulator import IosDevice, apply_traps, build_traps, check_consistency, default_persona
from honeyios.ios_emulator.ipv4 import (
    classful_prefix,
    format_ip,
    is_usable_host,
    mask_to_prefix,
    parse_ip,
    prefix_to_mask,
)
from honeyios.ios_emulator.parser import ParseOk, help_options, parse, resolve_interface, tokenize
from honeyios.ios_emulator.persona import InterfaceConfig, StaticRoute
from honeyios.ios_emulator.traps import TrapTokens

GOLDEN = json.loads((Path(__file__).parent / "golden" / "emulator.json").read_text(encoding="utf-8"))
TOKENS = TrapTokens(**GOLDEN["tokens"])
NOW = datetime.fromisoformat(GOLDEN["now"])
TRAPS = build_traps(TOKENS)
PERSONA = apply_traps(default_persona(), TRAPS)

# `enable secret` and `username ... secret` hash with a random salt, in both implementations.
_HASH = re.compile(r"\$1\$[A-Za-z0-9]{4}\$[A-Za-z0-9./]{22}")


def _norm(text: str) -> str:
    return _HASH.sub("$1$<hash>", text)


@pytest.mark.parametrize("name", sorted(GOLDEN["sequences"]))
def test_sequence(name: str) -> None:
    expected = GOLDEN["sequences"][name]
    device = IosDevice(PERSONA, traps=TRAPS, now=lambda: NOW, src_ip="203.0.113.7", line="vty0")
    for step in expected["steps"]:
        if "help" in step:
            assert device.help(step["help"]) == step["output"], f"help {step['help']!r}"
        elif "auth" in step:
            assert device.check_auth_traps(*step["auth"]) == step["trapIds"]
        else:
            r = device.execute(step["input"])
            actual = {
                "input": step["input"],
                "output": _norm(r.output),
                "source": r.source,
                "trapIds": r.trap_ids,
                "pending": r.pending.kind if r.pending else None,
                "close": r.close,
                "mode": device.mode,
                "prompt": device.prompt(),
                "echo": device.pending_input.echo if device.pending_input else True,
            }
            assert actual == {**step, "output": _norm(step["output"])}, f"input {step['input']!r}"
    assert device.hostname == expected["hostname"]
    assert device.banner_motd == expected["bannerMotd"]


LOW: dict[str, Any] = GOLDEN["low"]
IFACES = [i.name for i in PERSONA.interfaces]


def test_ip_parsing() -> None:
    for case in LOW["ip"]:
        parsed = parse_ip(case["text"])
        assert parsed == case["parsed"], case
        assert (None if parsed is None else format_ip(parsed)) == case["formatted"]


def test_masks() -> None:
    host = parse_ip("192.168.10.1")
    assert host is not None
    for case in LOW["masks"]:
        mask = parse_ip(case["text"])
        assert mask is not None
        assert mask_to_prefix(mask) == case["prefix"], case
        assert is_usable_host(host, mask) == case["usable"], case
    assert [format_ip(prefix_to_mask(p)) for p in range(33)] == LOW["prefixToMask"]


def test_classful() -> None:
    texts = ["10.0.0.0", "172.16.0.0", "192.168.10.0", "224.0.0.1", "127.0.0.1", "191.255.0.0"]
    assert [classful_prefix(parse_ip(t) or 0) for t in texts] == LOW["classful"]


def test_tokenize_and_interfaces() -> None:
    for case in LOW["tokenize"]:
        assert [asdict(t) for t in tokenize(case["text"])] == case["tokens"]
    for case in LOW["resolveInterface"]:
        assert resolve_interface(case["text"], IFACES) == case["value"], case


def test_parse() -> None:
    for case in LOW["parse"]:
        r = parse(case["input"], case["mode"], IFACES)
        actual: dict[str, Any] = (
            {"kind": "ok", "id": r.definition.id, "args": r.args}
            if isinstance(r, ParseOk)
            else {k: v for k, v in asdict(r).items()}
        )
        assert actual == case["result"], case


def test_help_options() -> None:
    for case in LOW["help"]:
        assert [asdict(o) for o in help_options(case["input"], case["mode"])] == case["options"], case


def test_consistency() -> None:
    bad = default_persona()
    bad.interfaces = [
        InterfaceConfig(name="GigabitEthernet0/0", ip="10.0.0.0", mask="255.255.255.0", shutdown=False),
        InterfaceConfig(name="GigabitEthernet0/1", ip="10.0.0.5", mask="255.255.255.252", shutdown=False),
        InterfaceConfig(name="GigabitEthernet0/2", ip="10.1.0.1", mask="255.0.255.0", shutdown=False),
        InterfaceConfig(name="GigabitEthernet0/3", ip="x", mask="255.255.255.0", shutdown=True),
    ]
    bad.static_routes = [
        StaticRoute(network="10.0.0.1", mask="255.255.255.0", next_hop="10.0.0.9"),
        StaticRoute(network="172.16.0.0", mask="255.255.0.0", next_hop="8.8.8.8"),
        StaticRoute(network="bad", mask="255.0.0.0", next_hop="10.0.0.1"),
    ]
    assert [asdict(v) for v in check_consistency(bad)] == LOW["consistency"]


def test_traps_and_persona() -> None:
    assert [
        {"id": t.id, "location": t.location, "text": t.text, "response": t.response} for t in TRAPS
    ] == LOW["traps"]
    assert PERSONA.model_dump(by_alias=True, exclude_none=True) == LOW["persona"]
