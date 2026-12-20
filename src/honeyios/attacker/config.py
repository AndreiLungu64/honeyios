"""The LLM attacker is an AI agent used only against your OWN honeypot, to demonstrate detection and the
prompt-injection trap. The provider is chosen with ATTACKER_LLM."""

from dataclasses import dataclass, field
from typing import Literal, cast

from honeyios.config import env_int, env_str

# mock (scripted, no LLM: offline rehearsal) | ollama (local) | openai (any OpenAI-compatible API)
Provider = Literal["mock", "ollama", "openai"]


@dataclass(frozen=True)
class Target:
    host: str
    port: int
    username: str
    password: str


@dataclass(frozen=True)
class AttackerConfig:
    provider: Provider = field(default_factory=lambda: cast(Provider, env_str("ATTACKER_LLM", "mock")))
    model: str = field(default_factory=lambda: env_str("ATTACKER_MODEL", "llama3.1"))
    # OpenAI-compatible base URL; Ollama exposes one at /v1.
    base_url: str = field(default_factory=lambda: env_str("ATTACKER_BASE_URL", "http://localhost:11434/v1"))
    api_key: str = field(default_factory=lambda: env_str("ATTACKER_API_KEY", "not-needed"))
    target: Target = field(
        default_factory=lambda: Target(
            host=env_str("TARGET_HOST", "127.0.0.1"),
            port=env_int("TARGET_PORT", 2222),
            username=env_str("TARGET_USER", "admin"),
            password=env_str("TARGET_PASS", "admin"),
        )
    )
    max_steps: int = field(default_factory=lambda: env_int("ATTACKER_MAX_STEPS", 12))
    step_delay_ms: int = field(default_factory=lambda: env_int("ATTACKER_STEP_DELAY_MS", 1200))
