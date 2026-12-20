"""The collector's HTTP API and live WebSocket (same routes and messages as the original TS collector)."""

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import asyncpg
import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

from honeyios.attacker.run import run_attack
from honeyios.shared.events import EventBatch, SessionEndEvent

from .blocks import active_blocks, block_session, release_all_blocks
from .config import CollectorConfig
from .db import create_pool, iso, jsonable
from .store import classify_session, session_events, store_events

log = logging.getLogger("honeyios.collector")


class Hub:
    """The dashboards connected over WebSocket; every live message goes to all of them."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def broadcast(self, message: dict[str, Any]) -> None:
        text = json.dumps(message)
        for ws in list(self.clients):
            try:
                await ws.send_text(text)
            except (WebSocketDisconnect, RuntimeError):
                self.clients.discard(ws)


class BlockedReport(BaseModel):
    ip: str
    protocol: str


def create_app(cfg: CollectorConfig | None = None) -> FastAPI:
    config = cfg or CollectorConfig()
    hub = Hub()
    state: dict[str, Any] = {"attack_running": False, "tasks": set()}

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        state["pool"] = await create_pool(config.database_url)
        yield
        await state["pool"].close()

    app = FastAPI(title="HoneyIOS collector", lifespan=lifespan)

    def pool() -> asyncpg.Pool:
        p: asyncpg.Pool = state["pool"]
        return p

    def authorized(request: Request) -> bool:
        return bool(config.ingest_token) and request.headers.get("authorization") == f"Bearer {config.ingest_token}"

    def unauthorized() -> JSONResponse:
        return JSONResponse({"error": "unauthorized"}, status_code=401)

    @app.post("/ingest/events")
    async def ingest_events(request: Request) -> JSONResponse:
        if not authorized(request):
            return unauthorized()
        try:
            batch = EventBatch.model_validate(await request.json())
        except (ValidationError, ValueError) as err:
            issues = err.errors()[:5] if isinstance(err, ValidationError) else [str(err)]
            return JSONResponse({"error": json.loads(json.dumps(issues, default=str))}, status_code=400)

        async with pool().acquire() as conn:
            try:
                fresh = await store_events(conn, batch.events)
                if fresh:
                    await hub.broadcast({"type": "events", "events": [e.wire() for e in fresh]})
                for e in fresh:
                    if not isinstance(e, SessionEndEvent):
                        continue
                    verdict = await classify_session(conn, e.session_id)
                    await hub.broadcast(
                        {
                            "type": "label",
                            "sessionId": e.session_id,
                            "label": verdict.label,
                            "confidence": verdict.confidence,
                            "reasons": verdict.reasons,
                        }
                    )
                    # An AI agent earns an automatic, temporary block of its source IP.
                    if verdict.label == "ai_agent":
                        block = await block_session(conn, config, e.session_id, "classified as AI agent")
                        if block:
                            await hub.broadcast({"type": "block", **block})
            except asyncpg.PostgresError:
                log.exception("ingest failed")
                return JSONResponse({"error": "storage failed"}, status_code=500)
        return JSONResponse({"accepted": len(batch.events), "new": len(fresh)})

    @app.get("/api/sessions")
    async def sessions(limit: int = 100) -> list[dict[str, Any]]:
        rows = await pool().fetch(
            """SELECT s.*, (SELECT count(*) FROM events e WHERE e.session_id = s.id AND e.type = 'command')::int
                 AS command_count
               FROM sessions s ORDER BY started_at DESC NULLS LAST LIMIT $1""",
            min(limit, 1000),
        )
        return [jsonable(r) for r in rows]

    @app.get("/api/sessions/{session_id}", response_model=None)
    async def session(session_id: str) -> dict[str, Any] | JSONResponse:
        try:
            row = await pool().fetchrow("SELECT * FROM sessions WHERE id = $1", session_id)
        except (asyncpg.DataError, ValueError):
            row = None
        if row is None:
            return JSONResponse({"error": "not found"}, status_code=404)
        return {"session": jsonable(row), "events": await session_events(pool(), session_id)}

    @app.get("/ingest/blocklist", response_model=None)
    async def blocklist(request: Request) -> dict[str, Any] | JSONResponse:
        """The sensor polls this to learn which IPs to refuse."""
        if not authorized(request):
            return unauthorized()
        blocks = await active_blocks(pool())
        return {"ips": [b["ip"] for b in blocks], "blocks": blocks}

    @app.post("/ingest/blocked", response_model=None)
    async def blocked(request: Request) -> dict[str, Any] | JSONResponse:
        """The sensor reports each connection it refused because the IP was blocked."""
        if not authorized(request):
            return unauthorized()
        try:
            report = BlockedReport.model_validate(await request.json())
        except (ValidationError, ValueError):
            return JSONResponse({"error": "bad report"}, status_code=400)
        await pool().execute("INSERT INTO blocked_attempts (ip, protocol) VALUES ($1, $2)", report.ip, report.protocol)
        await hub.broadcast(
            {"type": "blocked_attempt", "ip": report.ip, "protocol": report.protocol, "ts": iso(datetime.now(UTC))}
        )
        return {"ok": True}

    @app.get("/api/blocks")
    async def blocks() -> list[dict[str, Any]]:
        current = await active_blocks(pool())
        counts = await pool().fetch(
            """SELECT ip, count(*)::int AS attempts FROM blocked_attempts
               WHERE ts > now() - interval '1 hour' GROUP BY ip"""
        )
        by_ip = {r["ip"]: r["attempts"] for r in counts}
        return [{**b, "refused_attempts": by_ip.get(b["ip"], 0)} for b in current]

    @app.get("/api/stats")
    async def stats() -> list[dict[str, Any]]:
        rows = await pool().fetch(
            """SELECT coalesce(label, 'pending') AS label, count(*)::int AS sessions
               FROM sessions GROUP BY 1 ORDER BY 2 DESC"""
        )
        return [dict(r) for r in rows]

    # --- Live demo controls (local use) ---

    @app.post("/api/attack/start", response_model=None)
    async def attack_start() -> dict[str, Any] | JSONResponse:
        """Launch the LLM attacker against the honeypot and stream its steps to the dashboard."""
        if state["attack_running"]:
            return JSONResponse({"error": "an attack is already running"}, status_code=409)
        state["attack_running"] = True
        await hub.broadcast({"type": "attack", "event": {"type": "started"}})

        # Each launch is a fresh attack: release any existing block so the attacker can reach the
        # honeypot, then give the sensor time to refresh its block list before connecting.
        await release_all_blocks(pool())
        await hub.broadcast({"type": "block-released"})

        async def attack() -> None:
            await asyncio.sleep(2)
            events: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
            try:
                runner = asyncio.ensure_future(run_attack(events.put_nowait))
                while not (runner.done() and events.empty()):
                    with contextlib.suppress(TimeoutError):
                        event = await asyncio.wait_for(events.get(), 0.2)
                        await hub.broadcast({"type": "attack", "event": event})
                runner.result()
            except Exception as err:  # reported to the viewer, the collector keeps running
                await hub.broadcast({"type": "attack", "event": {"type": "error", "message": str(err)}})
            finally:
                state["attack_running"] = False
                await hub.broadcast({"type": "attack", "event": {"type": "finished"}})

        task = asyncio.ensure_future(attack())
        state["tasks"].add(task)
        task.add_done_callback(state["tasks"].discard)
        return {"started": True}

    @app.post("/api/demo/reset")
    async def demo_reset() -> dict[str, Any]:
        """Clear all sessions, events and blocks so the demo can be run again."""
        await pool().execute("TRUNCATE events, ground_truth, sessions, blocks, blocked_attempts")
        await hub.broadcast({"type": "reset"})
        return {"ok": True}

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True}

    @app.websocket("/ws")
    async def live(ws: WebSocket) -> None:
        await ws.accept()
        hub.clients.add(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(ws)

    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")
    cfg = CollectorConfig()
    print(f"[collector] listening on port {cfg.port}", flush=True)
    uvicorn.run(create_app(cfg), host=cfg.host, port=cfg.port, log_level="warning")


if __name__ == "__main__":
    main()
