"""Event recording.

Events are written to a local JSONL file first (nothing is lost if the collector is down), then
uploaded in batches. Uploads are at-least-once; the collector ignores duplicate eventIds.
"""

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import httpx

from honeyios.shared.events import SensorEvent, sensor_event_adapter

log = logging.getLogger("honeyios.uploader")


class Uploader:
    MAX_QUEUE = 50_000
    BATCH = 200

    def __init__(self, url: str, token: str) -> None:
        self._url = url
        self._token = token
        self._queue: list[dict[str, Any]] = []
        self._timer: asyncio.TimerHandle | None = None
        self._backoff_s = 2.0
        self._sending = False
        self._tasks: set[asyncio.Task[None]] = set()

    def enqueue(self, event: dict[str, Any]) -> None:
        self._queue.append(event)
        if len(self._queue) > self.MAX_QUEUE:
            del self._queue[: len(self._queue) - self.MAX_QUEUE]
        self._schedule(0.5)

    def _schedule(self, delay_s: float) -> None:
        if self._timer is not None:
            return
        loop = asyncio.get_running_loop()
        self._timer = loop.call_later(delay_s, self._fire)

    def _fire(self) -> None:
        self._timer = None
        task = asyncio.ensure_future(self.flush())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def flush(self) -> None:
        if self._sending or not self._queue:
            return
        self._sending = True
        batch = self._queue[: self.BATCH]
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                res = await client.post(
                    f"{self._url}/ingest/events",
                    json={"events": batch},
                    headers={"authorization": f"Bearer {self._token}"},
                )
            if res.status_code >= 300:
                raise RuntimeError(f"collector answered {res.status_code}")
            del self._queue[: len(batch)]
            self._backoff_s = 2.0
            if self._queue:
                self._schedule(0)
        except (httpx.HTTPError, RuntimeError) as err:
            log.warning("%s; retrying in %ss", err, self._backoff_s)
            self._schedule(self._backoff_s)
            self._backoff_s = min(self._backoff_s * 2, 60.0)
        finally:
            self._sending = False


class EventSink:
    def __init__(self, file: Path, uploader: Uploader | None) -> None:
        self._file = file
        self._uploader = uploader

    def emit(self, event: SensorEvent) -> None:
        # Validate exactly as the collector will, so a bad event fails here, loudly.
        wire = sensor_event_adapter.validate_python(event).wire()
        with self._file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(wire, separators=(",", ":"), ensure_ascii=False) + "\n")
        if self._uploader is not None:
            self._uploader.enqueue(wire)

    async def flush(self) -> None:
        if self._uploader is not None:
            await self._uploader.flush()
