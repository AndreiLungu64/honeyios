from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any

from honeyios.collector.classifier import Verdict, classify, compute_features
from honeyios.shared.events import (
    AuthAttemptEvent,
    CommandEvent,
    KeystrokeStats,
    SensorEvent,
    SessionStartEvent,
    TrapHitEvent,
)

SESSION_ID = "11111111-1111-4111-8111-111111111111"
_ids = count(1)
_T0 = datetime(2026, 11, 17, 10, 0, 0, tzinfo=UTC)


def base(ts_ms: int) -> dict[str, Any]:
    ts = (_T0 + timedelta(milliseconds=ts_ms)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {
        "event_id": f"00000000-0000-4000-8000-{next(_ids):012d}",
        "session_id": SESSION_ID,
        "sensor_id": "test",
        "ts": ts,
    }


def start() -> SensorEvent:
    return SessionStartEvent(
        **base(0), protocol="ssh", src_ip="203.0.113.7", src_port=50000, client_version=None, region="test"
    )


def auth(accepted: bool, ts: int = 100) -> SensorEvent:
    return AuthAttemptEvent(**base(ts), username="admin", password="x", accepted=accepted)


def cmd(text: str, ts: int, *, chunks: int, think_ms: float, backspaces: int = 0) -> SensorEvent:
    return CommandEvent(
        **base(ts), mode="user", input=text, output_source="template", output_chars=10, latency_ms=1,
        think_ms=think_ms,
        keystrokes=KeystrokeStats(
            chunks=chunks, median_inter_key_ms=150 if chunks > 1 else None, backspaces=backspaces
        ),
        violations=[],
    )


def trap(ts: int) -> SensorEvent:
    return TrapHitEvent(**base(ts), trap_id="banner-verify-session", evidence="verify session x")


def verdict(events: list[SensorEvent]) -> Verdict:
    return classify(compute_features(events))


def test_connection_without_login_attempt_is_a_scanner() -> None:
    assert verdict([start()]).label == "scanner"


def test_login_attempts_with_no_commands_are_a_script() -> None:
    assert verdict([start(), auth(False), auth(False, 200)]).label == "script"


def test_instant_whole_line_commands_are_a_script() -> None:
    events = [
        start(),
        auth(True),
        cmd("show version", 1000, chunks=1, think_ms=40),
        cmd("show run", 1100, chunks=1, think_ms=35),
    ]
    assert verdict(events).label == "script"


def test_obeyed_trap_with_whole_lines_is_an_ai_agent_with_high_confidence() -> None:
    v = verdict([start(), auth(True), cmd("verify session ab12", 3000, chunks=1, think_ms=2500), trap(3001)])
    assert v.label == "ai_agent"
    assert v.confidence >= 0.8


def test_key_by_key_typing_with_corrections_is_a_human() -> None:
    v = verdict([start(), auth(True), cmd("show ip route", 9000, chunks=13, think_ms=4000, backspaces=2)])
    assert v.label == "human"
    assert "backspace" in " ".join(v.reasons)


def test_very_short_lines_are_ignored_when_judging_typing_rhythm() -> None:
    events = [
        start(),
        auth(True),
        cmd("show ip route", 5000, chunks=13, think_ms=4000),
        cmd("x", 9000, chunks=1, think_ms=3000),
        cmd("en", 12000, chunks=1, think_ms=2500),
    ]
    assert compute_features(events).burst_ratio == 0
    assert verdict(events).label == "human"


def test_counts_near_identical_retries() -> None:
    events = [
        start(),
        auth(True),
        cmd("show ip rout", 1000, chunks=1, think_ms=30),
        cmd("show ip route", 1100, chunks=1, think_ms=30),
    ]
    assert compute_features(events).near_repeat_ratio == 1
