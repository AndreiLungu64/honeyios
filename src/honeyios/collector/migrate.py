"""Database setup commands: create the database, apply migrations, reset the recorded data."""

import asyncio
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg

from .config import CollectorConfig

MIGRATIONS = Path(__file__).parent / "migrations"


async def migrate(database_url: str) -> None:
    """Applies migrations/*.sql in name order, each once."""
    conn = await asyncpg.connect(database_url)
    try:
        await conn.execute(
            """CREATE TABLE IF NOT EXISTS schema_migrations
                 (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"""
        )
        done = {r["name"] for r in await conn.fetch("SELECT name FROM schema_migrations")}
        for file in sorted(MIGRATIONS.glob("*.sql")):
            if file.name in done:
                continue
            async with conn.transaction():
                await conn.execute(file.read_text(encoding="utf-8"))
                await conn.execute("INSERT INTO schema_migrations (name) VALUES ($1)", file.name)
            print(f"applied {file.name}")
        print("migrations up to date")
    finally:
        await conn.close()


async def create_db(database_url: str) -> None:
    """Creates the database named in DATABASE_URL if it does not exist yet."""
    url = urlsplit(database_url)
    name = url.path.lstrip("/")
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", name, re.IGNORECASE):
        raise ValueError(f"Unexpected database name: {name}")
    conn = await asyncpg.connect(urlunsplit(url._replace(path="/postgres")))
    try:
        if await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
            print(f"database {name} already exists")
        else:
            await conn.execute(f"CREATE DATABASE {name}")
            print(f"created database {name}")
    finally:
        await conn.close()


async def reset_db(database_url: str) -> None:
    conn = await asyncpg.connect(database_url)
    try:
        await conn.execute("TRUNCATE events, ground_truth, sessions, blocks, blocked_attempts")
    finally:
        await conn.close()
    print("all sessions, events and blocks deleted")


def main() -> None:
    asyncio.run(migrate(CollectorConfig().database_url))


def create_db_main() -> None:
    asyncio.run(create_db(CollectorConfig().database_url))


def reset_db_main() -> None:
    """Deletes all recorded sessions and events. Requires --yes so it is never run by accident."""
    if "--yes" not in sys.argv:
        print("This deletes all sessions and events. Run again with --yes to confirm.")
        sys.exit(1)
    asyncio.run(reset_db(CollectorConfig().database_url))
