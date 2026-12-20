"""PostgreSQL access (asyncpg) and conversion of rows to the JSON the dashboard expects."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import asyncpg
from asyncpg.pool import PoolConnectionProxy

# A connection taken from the pool, or a plain one (scripts, tests).
Conn = asyncpg.Connection | PoolConnectionProxy
# Anything a single query can run on.
Queryable = Conn | asyncpg.Pool


async def _init_connection(conn: asyncpg.Connection) -> None:
    # json/jsonb columns go in and come out as Python objects.
    for name in ("json", "jsonb"):
        await conn.set_type_codec(name, encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


async def create_pool(database_url: str) -> asyncpg.Pool:
    if not database_url:
        raise RuntimeError("DATABASE_URL is not set (see .env.example)")
    return await asyncpg.create_pool(database_url, min_size=1, max_size=10, init=_init_connection)


def iso(value: datetime) -> str:
    """Timestamps as JavaScript's toISOString() writes them: UTC, milliseconds, trailing Z."""
    utc = value.astimezone(UTC)
    return f"{utc.strftime('%Y-%m-%dT%H:%M:%S')}.{utc.microsecond // 1000:03d}Z"


def parse_iso(text: str) -> datetime:
    return datetime.fromisoformat(text)


def jsonable(row: asyncpg.Record | dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in dict(row).items():
        if isinstance(value, datetime):
            out[key] = iso(value)
        elif isinstance(value, uuid.UUID):
            out[key] = str(value)
        elif isinstance(value, float):
            # `real` columns come back with float32 noise (0.8500000238...).
            out[key] = round(value, 6)
        else:
            out[key] = value
    return out
