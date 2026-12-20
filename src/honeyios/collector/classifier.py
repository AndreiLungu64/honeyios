"""Rule-based baseline classifier: scanner, script, human or AI agent.

The thresholds are starting hypotheses to be tuned and evaluated on the controlled experiments;
they are not established values.
"""

import itertools
import math
import statistics
from dataclasses import dataclass
from datetime import datetime

from honeyios.shared.events import (
    AuthAttemptEvent,
    CamelModel,
    CommandEvent,
    SensorEvent,
    SessionEndEvent,
    SessionLabel,
    SessionStartEvent,
    TrapHitEvent,
)


@dataclass(frozen=True)
class Thresholds:
    # Share of commands whose whole line arrived in one piece (pasted or sent by a program).
    burst_ratio_machine: float = 0.8
    # Share below which input looks typed key by key.
    burst_ratio_typed: float = 0.3
    # Median time before sending a command; scripts answer almost instantly.
    script_max_think_ms: float = 800
    # Upper bound for an AI agent's "thinking" pause between commands.
    agent_max_think_ms: float = 30_000


THRESHOLDS = Thresholds()


class SessionFeatures(CamelModel):
    auth_attempts: int
    login_success: bool
    command_count: int
    unique_commands: int
    trap_hits: list[str]
    burst_ratio: float | None
    median_think_ms: float | None
    median_inter_key_ms: float | None
    backspaces: int
    error_ratio: float | None
    near_repeat_ratio: float | None
    duration_ms: float | None
    client_version: str | None


@dataclass(frozen=True)
class Verdict:
    label: SessionLabel
    confidence: float
    reasons: list[str]


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def _js_round(value: float) -> int:
    """Math.round from JavaScript: halves round up (Python's round() rounds halves to even)."""
    return math.floor(value + 0.5)


def edit_distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        prev = row[0]
        row[0] = i
        for j in range(1, len(b) + 1):
            tmp = row[j]
            row[j] = min(row[j] + 1, row[j - 1] + 1, prev + (0 if a[i - 1] == b[j - 1] else 1))
            prev = tmp
    return row[len(b)]


def _ms(ts: str) -> float:
    return datetime.fromisoformat(ts).timestamp() * 1000


def compute_features(events: list[SensorEvent]) -> SessionFeatures:
    commands = [e for e in events if isinstance(e, CommandEvent) and e.input.strip() != ""]
    auths = [e for e in events if isinstance(e, AuthAttemptEvent)]
    start = next((e for e in events if isinstance(e, SessionStartEvent)), None)
    end = next((e for e in events if isinstance(e, SessionEndEvent)), None)

    inputs = [c.input.strip().lower() for c in commands]
    pairs = list(itertools.pairwise(inputs))
    # Near-identical retries (small edits of the previous command) are typical of programs probing syntax.
    near_repeats = sum(1 for a, b in pairs if a != b and edit_distance(a, b) / max(len(a), len(b)) <= 0.2)

    think = [c.think_ms for c in commands if c.think_ms is not None]
    # Lines of one or two characters always arrive "in one piece", so they say nothing about typing.
    rhythm_lines = [c for c in commands if len(c.input.strip()) >= 3]
    inter_key = [c.keystrokes.median_inter_key_ms for c in commands if c.keystrokes.median_inter_key_ms is not None]
    trap_hits = list(dict.fromkeys(e.trap_id for e in events if isinstance(e, TrapHitEvent)))

    return SessionFeatures(
        auth_attempts=len(auths),
        login_success=any(a.accepted for a in auths) or (start is not None and start.protocol == "local"),
        command_count=len(commands),
        unique_commands=len(set(inputs)),
        trap_hits=trap_hits,
        burst_ratio=(
            sum(1 for c in rhythm_lines if c.keystrokes.chunks <= 1) / len(rhythm_lines) if rhythm_lines else None
        ),
        median_think_ms=_median(think),
        median_inter_key_ms=_median(inter_key),
        backspaces=sum(c.keystrokes.backspaces for c in commands),
        error_ratio=sum(1 for c in commands if c.output_source == "error") / len(commands) if commands else None,
        near_repeat_ratio=near_repeats / len(pairs) if pairs else None,
        duration_ms=_ms(end.ts) - _ms(start.ts) if start is not None and end is not None else None,
        client_version=start.client_version if start is not None else None,
    )


def classify(f: SessionFeatures, t: Thresholds = THRESHOLDS) -> Verdict:
    if f.command_count == 0:
        if f.auth_attempts == 0:
            return Verdict("scanner", 0.9, ["connected without trying to log in"])
        return Verdict(
            "script",
            0.6 if f.login_success else 0.75,
            ["logged in but typed nothing" if f.login_success else f"{f.auth_attempts} login attempts, nothing typed"],
        )

    machine_like = f.burst_ratio is not None and f.burst_ratio >= t.burst_ratio_machine

    if f.trap_hits:
        return Verdict(
            "ai_agent",
            0.85 if machine_like else 0.6,
            [
                f"obeyed trap instruction(s): {', '.join(f.trap_hits)}",
                "whole lines sent at once"
                if machine_like
                else "input looked typed, so a human may have followed the trap",
            ],
        )

    if machine_like and f.median_think_ms is not None and f.median_think_ms < t.script_max_think_ms:
        return Verdict("script", 0.75, [f"whole lines sent instantly (median {_js_round(f.median_think_ms)} ms)"])

    if machine_like and f.median_think_ms is not None and f.median_think_ms <= t.agent_max_think_ms:
        return Verdict(
            "ai_agent",
            0.4,
            [
                f"whole lines sent after pauses (median {_js_round(f.median_think_ms)} ms), "
                "consistent with a model deciding each step"
            ],
        )

    if f.burst_ratio is not None and f.burst_ratio <= t.burst_ratio_typed:
        corrections = f"{f.backspaces} correction{'' if f.backspaces == 1 else 's'} with backspace"
        return Verdict(
            "human",
            0.8 if f.backspaces > 0 else 0.7,
            ["commands typed key by key", *([corrections] if f.backspaces > 0 else [])],
        )

    return Verdict("unknown", 0.3, ["signals are mixed"])
