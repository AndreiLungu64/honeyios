from dataclasses import dataclass, field

from honeyios.config import env_int, env_str


@dataclass(frozen=True)
class CollectorConfig:
    host: str = field(default_factory=lambda: env_str("COLLECTOR_HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: env_int("COLLECTOR_PORT", 4000))
    ingest_token: str = field(default_factory=lambda: env_str("INGEST_TOKEN", ""))
    database_url: str = field(default_factory=lambda: env_str("DATABASE_URL", ""))
    # How long an AI agent's IP stays blocked.
    block_minutes: int = field(default_factory=lambda: env_int("BLOCK_MINUTES", 10))
    # IPs here are never blocked (the student's own admin machine). Loopback is NOT listed by default,
    # so a local demo can block the simulated attacker and show it working.
    block_allowlist: frozenset[str] = field(
        default_factory=lambda: frozenset(
            ip.strip() for ip in env_str("BLOCK_ALLOWLIST", "").split(",") if ip.strip()
        )
    )
