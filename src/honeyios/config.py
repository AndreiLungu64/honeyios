"""Paths and .env loading shared by every part of HoneyIOS."""

import os
from pathlib import Path

from dotenv import load_dotenv

# The repository root (where .env and data/ live). HONEYIOS_ROOT overrides it, e.g. in a container.
ROOT_DIR = Path(os.environ.get("HONEYIOS_ROOT") or Path(__file__).resolve().parents[2])
load_dotenv(ROOT_DIR / ".env")

DATA_DIR = ROOT_DIR / "data"


def env_str(name: str, fallback: str) -> str:
    return os.environ.get(name) or fallback


def env_int(name: str, fallback: int) -> int:
    value = os.environ.get(name)
    return int(value) if value else fallback


def env_optional(name: str) -> str | None:
    return os.environ.get(name) or None
