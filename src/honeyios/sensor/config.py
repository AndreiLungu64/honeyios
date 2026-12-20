from dataclasses import dataclass, field

from honeyios.config import DATA_DIR, env_int, env_optional, env_str


@dataclass(frozen=True)
class Limits:
    idle_ms: int
    max_duration_ms: int
    max_commands: int


@dataclass(frozen=True)
class SensorConfig:
    sensor_id: str = field(default_factory=lambda: env_str("SENSOR_ID", "local-dev"))
    region: str = field(default_factory=lambda: env_str("SENSOR_REGION", "local"))
    ssh_port: int = field(default_factory=lambda: env_int("SSH_PORT", 2222))
    telnet_port: int = field(default_factory=lambda: env_int("TELNET_PORT", 2323))
    collector_url: str | None = field(default_factory=lambda: env_optional("COLLECTOR_URL"))
    collector_token: str = field(default_factory=lambda: env_str("COLLECTOR_TOKEN", ""))
    # A login succeeds on this attempt number even with unknown credentials, so attackers get in.
    accept_after_attempts: int = field(default_factory=lambda: env_int("ACCEPT_AFTER_ATTEMPTS", 3))
    limits: Limits = field(
        default_factory=lambda: Limits(
            idle_ms=env_int("IDLE_TIMEOUT_MS", 5 * 60_000),
            max_duration_ms=env_int("MAX_SESSION_MS", 30 * 60_000),
            max_commands=env_int("MAX_COMMANDS", 500),
        )
    )


def data_dir() -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return str(DATA_DIR)
