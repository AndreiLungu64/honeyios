"""Shared setup for the network sensor and the local REPL."""

from dataclasses import dataclass
from pathlib import Path
from typing import cast

from honeyios.ios_emulator import TrapTokens, apply_traps, build_traps, default_persona, random_trap_tokens
from honeyios.shared.events import Protocol

from .auth import AuthPolicy
from .blocklist import Blocklist
from .config import SensorConfig, data_dir
from .events import EventSink, Uploader
from .session import Session, SessionOptions
from .ssh_server import SessionBase, SessionFactory


@dataclass
class Runtime:
    config: SensorConfig
    tokens: TrapTokens
    sink: EventSink
    blocklist: Blocklist
    create_session: SessionFactory

    # The block list is the connection guard for both listeners.
    def is_blocked(self, ip: str) -> bool:
        return self.blocklist.is_blocked(ip)

    def report_refused(self, ip: str, protocol: str) -> None:
        self.blocklist.report_refused(ip, protocol)


def create_runtime(config: SensorConfig | None = None) -> Runtime:
    cfg = config or SensorConfig()
    tokens = random_trap_tokens()
    traps = build_traps(tokens)
    persona = apply_traps(default_persona(), traps)
    uploader = Uploader(cfg.collector_url, cfg.collector_token) if cfg.collector_url else None
    sink = EventSink(Path(data_dir()) / f"events-{cfg.sensor_id}.jsonl", uploader)
    auth = AuthPolicy(cfg.accept_after_attempts)
    blocklist = Blocklist(cfg.collector_url, cfg.collector_token)

    def create_session(base: SessionBase) -> Session:
        return Session(
            SessionOptions(
                sensor_id=cfg.sensor_id,
                region=cfg.region,
                protocol=cast(Protocol, base.protocol),
                src_ip=base.src_ip,
                src_port=base.src_port,
                client_version=base.client_version,
                persona=persona,
                traps=traps,
                sink=sink,
                auth=auth,
                login_prompt=base.login_prompt,
                limits=cfg.limits,
            )
        )

    return Runtime(cfg, tokens, sink, blocklist, create_session)
