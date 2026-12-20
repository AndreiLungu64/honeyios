"""Blocking: an AI agent's source IP is refused for a while (like a Cisco ACL "deny host")."""

from typing import Any

from .config import CollectorConfig
from .db import Conn, Queryable, jsonable


async def block_session(conn: Conn, cfg: CollectorConfig, session_id: str, reason: str) -> dict[str, Any] | None:
    """Adds a block for the session's source IP. Returns the block, or None if the IP is on the
    allowlist or already blocked."""
    ip = await conn.fetchval("SELECT src_ip FROM sessions WHERE id = $1", session_id)
    if not ip or ip in cfg.block_allowlist:
        return None
    if await conn.fetchval("SELECT 1 FROM active_blocks WHERE ip = $1", ip):
        return None
    row = await conn.fetchrow(
        """INSERT INTO blocks (ip, reason, session_id, expires_at)
           VALUES ($1, $2, $3, now() + make_interval(mins => $4))
           RETURNING ip, reason, session_id, created_at, expires_at""",
        ip, reason, session_id, cfg.block_minutes,
    )
    return jsonable(row) if row else None


async def active_blocks(conn: Queryable) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        "SELECT ip, reason, session_id, created_at, expires_at FROM active_blocks ORDER BY expires_at DESC"
    )
    return [jsonable(r) for r in rows]


async def release_all_blocks(conn: Queryable) -> None:
    await conn.execute("UPDATE blocks SET released_at = now() WHERE released_at IS NULL")
