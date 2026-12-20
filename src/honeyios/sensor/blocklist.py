"""Local copy of the collector's block list, refreshed every few seconds.

Also reports each connection the sensor refuses. If the collector is unreachable the last known
list is kept, so blocking keeps working during a brief outage.
"""

import asyncio
import contextlib

import httpx


class Blocklist:
    def __init__(self, url: str | None, token: str, interval_s: float = 1.5) -> None:
        self._url = url
        self._token = token
        self._interval_s = interval_s
        self._blocked: set[str] = set()
        self._task: asyncio.Task[None] | None = None
        self._reports: set[asyncio.Task[None]] = set()

    def start(self) -> None:
        if self._url:
            self._task = asyncio.ensure_future(self._run())

    def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()

    def is_blocked(self, ip: str) -> bool:
        return ip in self._blocked

    async def _run(self) -> None:
        while True:
            await self.refresh()
            await asyncio.sleep(self._interval_s)

    async def refresh(self) -> None:
        if not self._url:
            return
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                res = await client.get(
                    f"{self._url}/ingest/blocklist", headers={"authorization": f"Bearer {self._token}"}
                )
            if res.status_code >= 300:
                return
            self._blocked = set(res.json()["ips"])
        except (httpx.HTTPError, ValueError, KeyError):
            pass  # keep the previous list

    def report_refused(self, ip: str, protocol: str) -> None:
        task = asyncio.ensure_future(self._report(ip, protocol))
        self._reports.add(task)
        task.add_done_callback(self._reports.discard)

    async def _report(self, ip: str, protocol: str) -> None:
        if not self._url:
            return
        with contextlib.suppress(httpx.HTTPError):  # best effort
            async with httpx.AsyncClient(timeout=5) as client:
                await client.post(
                    f"{self._url}/ingest/blocked",
                    json={"ip": ip, "protocol": protocol},
                    headers={"authorization": f"Bearer {self._token}"},
                )
