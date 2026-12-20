"""Writing events and keeping the sessions table and the classifier's verdict up to date."""

from typing import Any

from honeyios.shared.events import SensorEvent, SessionEndEvent, SessionStartEvent, parse_event

from .classifier import Verdict, classify, compute_features
from .db import Conn, Queryable, parse_iso


async def store_events(conn: Conn, events: list[SensorEvent]) -> list[SensorEvent]:
    """Writes a batch of events. Returns only the events that were new, so a batch re-sent by a sensor
    (at-least-once delivery) changes nothing the second time."""
    fresh: list[SensorEvent] = []
    async with conn.transaction():
        for e in events:
            status = await conn.execute(
                """INSERT INTO events (event_id, session_id, sensor_id, type, ts, payload)
                   VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT (event_id) DO NOTHING""",
                e.event_id, e.session_id, e.sensor_id, e.type, parse_iso(e.ts), e.wire(),
            )
            if status.endswith(" 0"):
                continue
            fresh.append(e)

            if isinstance(e, SessionStartEvent):
                await conn.execute(
                    """INSERT INTO sessions
                         (id, sensor_id, region, protocol, src_ip, src_port, client_version, started_at)
                       VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                       ON CONFLICT (id) DO UPDATE SET region = $3, protocol = $4, src_ip = $5, src_port = $6,
                         client_version = $7, started_at = $8""",
                    e.session_id, e.sensor_id, e.region, e.protocol, e.src_ip, e.src_port, e.client_version,
                    parse_iso(e.ts),
                )
            elif isinstance(e, SessionEndEvent):
                await conn.execute(
                    """INSERT INTO sessions (id, sensor_id, ended_at, end_reason, login_success)
                       VALUES ($1, $2, $3, $4, $5)
                       ON CONFLICT (id) DO UPDATE SET ended_at = $3, end_reason = $4, login_success = $5""",
                    e.session_id, e.sensor_id, parse_iso(e.ts), e.reason, e.login_success,
                )
    return fresh


async def session_events(conn: Queryable, session_id: str) -> list[dict[str, Any]]:
    rows = await conn.fetch("SELECT payload FROM events WHERE session_id = $1 ORDER BY ts, received_at", session_id)
    return [r["payload"] for r in rows]


async def classify_session(conn: Conn, session_id: str) -> Verdict:
    events = [parse_event(p) for p in await session_events(conn, session_id)]
    features = compute_features(events)
    verdict = classify(features)
    await conn.execute(
        """UPDATE sessions SET label = $2, label_confidence = $3, label_reasons = $4, features = $5,
             classified_at = now() WHERE id = $1""",
        session_id, verdict.label, verdict.confidence, verdict.reasons, features.model_dump(by_alias=True),
    )
    return verdict
